"""Live sources (ADR 0003 §4): the engine reads at run time; the server keeps the secret
encrypted and gives it to each run's process; nothing on disk. And .env logins move in."""

from __future__ import annotations

import pytest
import yaml
from fastapi.testclient import TestClient

from ducta_server.server.dependencies import get_current_user
from ducta_server.server.models.auth import User

PASSWORD = "S3cret-Live!"
DEV = User(id="dev", username="dev", email="d@x", roles=["developer"])


@pytest.fixture
def project(tmp_path, monkeypatch):
    from ducta.console.templates import TemplateGenerator, TemplateType

    monkeypatch.chdir(tmp_path)
    root = tmp_path / "proj"
    TemplateGenerator(root).generate_project(TemplateType.MEDALLION_BASIC, "proj")
    return root


@pytest.fixture
def app(tmp_path, monkeypatch):
    from cryptography.fernet import Fernet

    from ducta_server.connect.database import DatabaseConnector
    from ducta_server.server.config import get_settings
    from ducta_server.server.db import engine as engine_module
    from ducta_server.server.db import migrate as migrate_module
    from ducta_server.server.db import session as session_module
    from ducta_server.server.main import create_app
    from ducta_server.server.services import live_credentials

    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'server.db'}")
    monkeypatch.setenv("DUCTA_SECRETS_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(engine_module, "_engine", None)
    monkeypatch.setattr(session_module, "_session_factory", None)
    monkeypatch.setattr(migrate_module, "_migrations_run", False)
    monkeypatch.setattr(live_credentials, "_engine", None)
    monkeypatch.setattr("ducta.gate.gateway.netguard.resolved_addresses", lambda host: ["10.0.0.5"])
    monkeypatch.setattr(
        DatabaseConnector, "test", lambda self: {"ok": True, "server_version": "16"}
    )
    monkeypatch.setattr(
        DatabaseConnector,
        "list_tables",
        lambda self, schema=None: [{"name": "orders", "kind": "table"}],
    )
    get_settings.cache_clear()
    application = create_app()
    application.dependency_overrides[get_current_user] = lambda: DEV
    yield application
    get_settings.cache_clear()


def test_a_bound_postgres_table_is_read_live_with_no_secret_on_disk(app, project):
    from ducta_server.server.services.live_credentials import env_for_project

    src = {"source": str(project)}
    with TestClient(app) as client:
        body = {"name": "ERP", "connection": {"kind": "postgresql", "host": "db.internal", "port": 5432,
                                              "database": "sales", "username": "reader", "password": PASSWORD}}  # fmt: skip
        sid = client.post("/api/projects/proj/sources/databases", params=src, json=body).json()[
            "id"
        ]
        live = client.post(f"/api/projects/proj/sources/{sid}/live", params=src,
                           json={"tables": [{"schema": "public", "table": "orders"}]})  # fmt: skip
        assert live.status_code == 200, live.text
        assert live.json()["details"]["ingest_nodes"]["public.orders"] == {
            "kind": "ingest",
            "ingest": {"source": "erp", "table": "public.orders"},
        }

        sources = yaml.safe_load((project / "config" / "sources.yaml").read_text())["sources"]
        assert sources["erp"] == {"type": "postgresql", "host": "db.internal", "port": 5432, "database": "sales",
                                  "description": sources["erp"]["description"]}  # fmt: skip
        on_disk = "".join(
            p.read_text(errors="ignore")
            for p in project.rglob("*")
            if p.is_file() and p.stat().st_size < 1e6
        )
        assert PASSWORD not in on_disk and not (project / ".env").exists()

        assert env_for_project("proj") == {"ERP_USER": "reader", "ERP_PASSWORD": PASSWORD}

        assert client.delete(f"/api/projects/proj/sources/{sid}", params=src).status_code == 204
        assert "erp" not in (
            yaml.safe_load((project / "config" / "sources.yaml").read_text())["sources"] or {}
        )
        assert env_for_project("proj") == {}


def test_a_sqlite_source_is_imported_not_live(app, project):
    import sqlite3

    sqlite3.connect(project / "x.db").execute("create table t (a int)").connection.commit()
    src = {"source": str(project)}
    with TestClient(app) as client:
        sid = client.post("/api/projects/proj/sources/databases", params=src,
                          json={"name": "X", "connection": {"kind": "sqlite", "path": "x.db"}}).json()["id"]  # fmt: skip
        r = client.post(
            f"/api/projects/proj/sources/{sid}/live", params=src, json={"tables": [{"table": "t"}]}
        )
        assert r.status_code == 409


def test_env_logins_move_into_encrypted_connections(app, project):
    from ducta.setting.connections import ConnectionSpec, IngestionService

    from ducta_server.server.services.env_migration import import_env_credentials
    from ducta_server.server.services.live_credentials import env_for_project

    IngestionService(project).create_connection(
        ConnectionSpec("warehouse", "postgresql", "db.internal", 5432, "sales", "reader", PASSWORD)
    )
    assert PASSWORD in (project / ".env").read_text()
    with TestClient(app) as client:
        moved = client.portal.call(
            lambda: import_env_credentials("proj", project, DEV, allow_keychain=False)
        )
        assert moved == [
            {"name": "warehouse", "moved": True, "connection_id": moved[0]["connection_id"]}
        ]
        assert PASSWORD not in (project / ".env").read_text()
        assert env_for_project("proj") == {
            "WAREHOUSE_USER": "reader",
            "WAREHOUSE_PASSWORD": PASSWORD,
        }
        listed = client.get("/api/projects/proj/sources", params={"source": str(project)}).json()
        assert [s["slug"] for s in listed] == ["warehouse"]


def test_a_folder_of_monthly_files_is_imported_as_one_dataset_and_read_live(app, project):
    data = project / "exports"
    data.mkdir()
    for m in (1, 2, 3):
        (data / f"ventas_2026_0{m}.csv").write_text(f"store,amount\nA,{m * 10}\nB,5\n")
    src = {"source": str(project)}
    with TestClient(app) as client:
        made = client.post("/api/connections", params=src, json={"name": "Exports", "kind": "folder",
                                                                  "config": {"location": "exports"}})  # fmt: skip
        assert made.status_code == 201, made.text
        sid = client.post("/api/projects/proj/sources/bind", params=src,
                          json={"connection_id": made.json()["id"], "name": "exports"}).json()["id"]  # fmt: skip
        tables = client.get(f"/api/projects/proj/sources/{sid}/tables", params=src).json()
        assert {"name": "ventas_*.csv", "kind": "pattern"} in tables
        imported = client.post(f"/api/projects/proj/sources/{sid}/import", params=src,
                               json={"tables": [{"table": "ventas_*.csv"}]})  # fmt: skip
        assert imported.status_code == 202
        done = client.get(f"/api/projects/proj/sources/{sid}", params=src).json()
        assert done["status"] == "ready" and done["details"]["rows"] == 6, done["details"]
        live = client.post(f"/api/projects/proj/sources/{sid}/live", params=src,
                           json={"tables": [{"table": "ventas_*.csv"}]}).json()  # fmt: skip
        assert "sources.exports.ventas_all" in live["details"]["live"]
    from ducta_server.projects.store.store import V2ProjectStore

    entry = V2ProjectStore.detect(project).project().catalog["sources.exports.ventas_all"]
    assert entry.format == "csv" and str(entry.path).endswith("exports/ventas_*.csv")


def test_s3_credentials_reach_a_run_as_the_engines_variables(app, project):
    from ducta_server.connect.secrets import encrypt
    from ducta_server.server.db.stores.connection_store import ConnectionStore
    from ducta_server.server.db.stores.source_store import SourceStore
    from ducta_server.server.services.live_credentials import env_for_project

    async def seed():
        store = ConnectionStore()
        conn = await store.create(name="Lake", kind="s3", scope="personal", owner=DEV,
                                  config={"location": "lake", "region": "eu-west-1"})  # fmt: skip
        await store.add_credential(
            conn["id"],
            encrypt({"access_key": "AKIAX", "secret_key": "s3cr3t"}, allow_keychain=False),
        )
        await SourceStore().create("proj", name="Lake", slug="lake", kind="s3", description=None, owner_id="dev",
                                   owner_name="dev", status="connected", connection_id=conn["id"],
                                   details={"live": ["sources.lake.orders"]})  # fmt: skip

    with TestClient(app) as client:
        client.portal.call(seed)
        assert env_for_project("proj") == {"AWS_ACCESS_KEY_ID": "AKIAX", "AWS_SECRET_ACCESS_KEY": "s3cr3t",
                                           "AWS_REGION": "eu-west-1"}  # fmt: skip


def test_a_unity_catalog_table_is_bound_and_read_live_on_databricks(app, project, monkeypatch):
    import importlib.util

    from ducta_server.projects.store.store import V2ProjectStore
    from ducta_server.server.services.live_credentials import env_for_project

    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec",
                        lambda name, *a: object() if name == "databricks.sqlalchemy" else real(name, *a))  # fmt: skip
    src = {"source": str(project)}
    body = {"name": "Lakehouse", "connection": {
        "kind": "databricks", "host": "adb-1.2.azuredatabricks.net", "http_path": "/sql/1.0/warehouses/abc",
        "catalog": "main", "password": "dapiTOKEN"}}  # fmt: skip
    with TestClient(app) as client:
        made = client.post("/api/projects/proj/sources/databases", params=src, json=body)
        assert made.status_code == 201, made.text
        sid = made.json()["id"]
        live = client.post(f"/api/projects/proj/sources/{sid}/live", params=src,
                           json={"tables": [{"schema": "sales", "table": "orders"}]})  # fmt: skip
        assert live.status_code == 200, live.text
        assert env_for_project("proj") == {"DATABRICKS_HOST": "adb-1.2.azuredatabricks.net",
                                           "DATABRICKS_TOKEN": "dapiTOKEN"}  # fmt: skip
    entry = V2ProjectStore.detect(project).project().catalog["sources.lakehouse.orders"]
    assert entry.table == "main.sales.orders"
