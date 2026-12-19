"""CONNECT routes: upload → preview → import a file; add, browse and import a database;
permissions, limits and credentials. The server's own SQLite database holds the sources."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ducta_server.server.dependencies import get_current_user
from ducta_server.server.models.auth import User

SALES = b"id;customer;amount;day\n1;Ana;10,5;2026-01-02\n2;Luis;7;2026-01-03\n"


def _user(role: str) -> User:
    return User(id=f"u-{role}", username=role, email=f"{role}@example.com", roles=[role])


@pytest.fixture
def project(tmp_path, monkeypatch) -> Path:
    from ducta import TemplateGenerator, TemplateType

    monkeypatch.chdir(tmp_path)
    root = tmp_path / "proj"
    TemplateGenerator(root).generate_project(TemplateType.MEDALLION_BASIC, "proj")
    return root


@pytest.fixture
def app(tmp_path, monkeypatch):
    from cryptography.fernet import Fernet

    from ducta_server.server.config import get_settings
    from ducta_server.server.db import engine as engine_module
    from ducta_server.server.db import migrate as migrate_module
    from ducta_server.server.db import session as session_module
    from ducta_server.server.main import create_app

    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'server.db'}")
    monkeypatch.setenv("DUCTA_SECRETS_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(engine_module, "_engine", None)
    monkeypatch.setattr(session_module, "_session_factory", None)
    monkeypatch.setattr(migrate_module, "_migrations_run", False)
    get_settings.cache_clear()
    yield create_app()
    get_settings.cache_clear()


def _client(app, role: str = "developer") -> TestClient:
    app.dependency_overrides[get_current_user] = lambda: _user(role)
    return TestClient(app)


def _url(project: Path, path: str = "") -> str:
    return f"/api/projects/proj/sources{path}"


def _src(project: Path) -> dict:
    return {"source": str(project)}


def _upload(client: TestClient, project: Path, name: str, data: bytes):
    return client.post(
        _url(project, "/uploads"),
        params={**_src(project), "filename": name},
        content=data,
        headers={"content-type": "application/octet-stream"},
    )


# ── files ───────────────────────────────────────────────────────────────────


def test_a_csv_is_uploaded_previewed_imported_and_readable_as_a_dataset(app, project):
    with _client(app) as client:
        up = _upload(client, project, "Ventas 2026.csv", SALES)
        assert up.status_code == 201, up.text
        body = up.json()
        assert body["kind"] == "csv" and body["preview"]["total_rows"] == 2
        assert body["preview"]["detected"]["delimiter"] == ";"

        again = client.get(
            _url(project, f"/uploads/{body['upload_id']}/preview"),
            params={**_src(project), "header": "false"},
        )
        assert again.json()["preview"]["total_rows"] == 3

        imported = client.post(
            _url(project, f"/uploads/{body['upload_id']}/import"),
            params=_src(project),
            json={"name": "Ventas 2026", "description": "Monthly sales"},
        )
        assert imported.status_code == 202, imported.text
        source = client.get(_url(project, f"/{imported.json()['id']}"), params=_src(project)).json()
        assert source["status"] == "ready", source
        assert source["slug"] == "ventas_2026" and source["owner"] == "developer"
        assert source["details"]["datasets"] == ["sources.ventas_2026"]
        assert source["details"]["rows"] == 2
        assert source["created_at"].endswith(("Z", "+00:00"))  # UTC, said so

        preview = client.get(
            "/api/projects/proj/datasets/sources.ventas_2026/preview", params=_src(project)
        ).json()
        assert preview["available"] and preview["total_rows"] == 2
        assert preview["rows"][0]["amount"] == 10.5

        listed = client.get(_url(project), params=_src(project)).json()
        assert [s["name"] for s in listed] == ["Ventas 2026"]

        # No pipeline uses it yet: the project's dataset list still has it (its page opens).
        names = [
            d["name"]
            for d in client.get("/api/projects/proj/datasets", params=_src(project)).json()[
                "datasets"
            ]
        ]
        assert "sources.ventas_2026" in names
    assert not (project / ".ducta" / "uploads" / body["upload_id"]).exists()
    assert "data/sources/" in (project / ".gitignore").read_text()


def test_an_xlsx_is_imported_from_the_sheet_chosen(app, project, tmp_path):
    import pandas as pd

    path = tmp_path / "book.xlsx"
    with pd.ExcelWriter(path) as writer:
        pd.DataFrame({"a": [1]}).to_excel(writer, sheet_name="Notas", index=False)
        pd.DataFrame({"store": ["A", "B"], "total": [2.5, 4.0]}).to_excel(
            writer, sheet_name="Ventas", index=False
        )
    with _client(app) as client:
        body = _upload(client, project, "book.xlsx", path.read_bytes()).json()
        assert [s["name"] for s in body["preview"]["sheets"]] == ["Notas", "Ventas"]
        imported = client.post(
            _url(project, f"/uploads/{body['upload_id']}/import"),
            params=_src(project),
            json={"name": "Libro", "options": {"sheet": "Ventas"}},
        ).json()
        source = client.get(_url(project, f"/{imported['id']}"), params=_src(project)).json()
        assert source["status"] == "ready"
        assert [c["name"] for c in source["details"]["columns"]] == ["store", "total"]


def test_bad_rows_fail_the_import_unless_skipped(app, project):
    data = SALES + b"3;Eva;1;2026-01-04;extra\n"
    with _client(app) as client:
        first = _upload(client, project, "a.csv", data).json()
        failed = client.post(
            _url(project, f"/uploads/{first['upload_id']}/import"),
            params=_src(project),
            json={"name": "Bad"},
        ).json()
        source = client.get(_url(project, f"/{failed['id']}"), params=_src(project)).json()
        assert source["status"] == "failed" and "line 4" in source["details"]["last_error"]

        second = _upload(client, project, "a.csv", data).json()
        ok = client.post(
            _url(project, f"/uploads/{second['upload_id']}/import"),
            params=_src(project),
            json={"name": "Skipping", "skip_invalid_rows": True},
        ).json()
        source = client.get(_url(project, f"/{ok['id']}"), params=_src(project)).json()
        assert source["status"] == "ready" and source["details"]["skipped_rows"] == 1


def test_an_oversized_upload_is_refused_and_leaves_nothing(app, project, monkeypatch):
    monkeypatch.setenv("DUCTA_UPLOAD_MAX_MB", "1")
    with _client(app) as client:
        r = _upload(client, project, "big.csv", b"a,b\n" + b"1,2\n" * 400_000)
    assert r.status_code == 413
    assert not any((project / ".ducta" / "uploads").glob("*/original*"))


@pytest.mark.parametrize(
    "name, data, status",
    [
        ("a.exe", b"MZ", 415),
        ("a.xlsm", b"PK", 415),
        ("a.csv", b"MZ\x00\x00binary", 415),
        ("a.csv", b"", 415),
    ],  # fmt: skip
)
def test_unsafe_or_unsupported_files_are_refused(app, project, name, data, status):
    with _client(app) as client:
        assert _upload(client, project, name, data).status_code == status


def test_a_viewer_reads_sources_but_cannot_add_or_import(app, project):
    with _client(app, "viewer") as client:
        assert client.get(_url(project), params=_src(project)).status_code == 200
        assert _upload(client, project, "a.csv", SALES).status_code == 403
        body = {"name": "x", "connection": {"kind": "sqlite", "path": "x.db"}}
        assert (
            client.post(_url(project, "/databases"), params=_src(project), json=body).status_code
            == 403
        )


def test_an_unknown_upload_or_source_is_404(app, project):
    with _client(app) as client:
        assert (
            client.get(
                _url(project, "/uploads/" + "0" * 32 + "/preview"), params=_src(project)
            ).status_code
            == 404
        )
        assert (
            client.get(
                _url(project, "/uploads/../../etc/preview"), params=_src(project)
            ).status_code
            == 404
        )
        assert client.get(_url(project, "/nope"), params=_src(project)).status_code == 404


# ── databases ───────────────────────────────────────────────────────────────


@pytest.fixture
def shop_db(project) -> str:
    path = project / "shop.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE orders (id INTEGER, customer TEXT, amount REAL)")
        conn.executemany(
            "INSERT INTO orders VALUES (?, ?, ?)", [(i, f"c{i}", i * 2.5) for i in range(30)]
        )
    return "shop.db"


def test_a_database_is_added_browsed_and_imported(app, project, shop_db):
    with _client(app) as client:
        conn = {"kind": "sqlite", "path": shop_db}
        assert client.post(
            _url(project, "/databases/test"), params=_src(project), json=conn
        ).json()["ok"]
        created = client.post(
            _url(project, "/databases"),
            params=_src(project),
            json={"name": "Shop", "connection": conn},
        )
        assert created.status_code == 201, created.text
        source = created.json()
        assert source["status"] == "connected" and source["config"]["path"] == "shop.db"
        sid = source["id"]
        tables = client.get(_url(project, f"/{sid}/tables"), params=_src(project)).json()
        assert tables == [{"name": "orders", "kind": "table"}]
        rows = client.get(
            _url(project, f"/{sid}/tables/preview"),
            params={**_src(project), "table": "orders", "limit": 3},
        ).json()
        assert len(rows["rows"]) == 3 and rows["total_rows"] == 30
        imported = client.post(
            _url(project, f"/{sid}/import"),
            params=_src(project),
            json={"tables": [{"table": "orders"}]},
        )
        assert imported.status_code == 202, imported.text
        done = client.get(_url(project, f"/{sid}"), params=_src(project)).json()
        assert done["status"] == "ready" and done["details"]["datasets"] == ["sources.shop.orders"]
        preview = client.get(
            "/api/projects/proj/datasets/sources.shop.orders/preview", params=_src(project)
        ).json()
        assert preview["total_rows"] == 30


def test_credentials_are_stored_encrypted_and_never_returned(app, project, tmp_path, monkeypatch):
    from ducta_server.connect.database import DatabaseConnector

    password = "S3cret-Pass!"
    body = {"name": "Prod", "connection": {"kind": "postgresql", "host": "db.internal", "port": 5432,
                                           "database": "sales", "username": "reader",
                                           "password": password}}  # fmt: skip
    monkeypatch.setattr("ducta.gate.gateway.netguard.resolved_addresses", lambda host: ["10.0.0.5"])
    with _client(app) as client:
        # A database that does not answer: refused, nothing stored, the password not echoed.
        monkeypatch.setattr(DatabaseConnector, "test", lambda self: (_ for _ in ()).throw(self._failed(
            RuntimeError(f"could not connect with {password}"))))  # fmt: skip
        r = client.post(_url(project, "/databases"), params=_src(project), json=body)
        assert r.status_code == 400 and password not in r.text
        assert client.get(_url(project), params=_src(project)).json() == []

        monkeypatch.setattr(
            DatabaseConnector, "test", lambda self: {"ok": True, "server_version": "16.1"}
        )
        created = client.post(_url(project, "/databases"), params=_src(project), json=body)
        assert created.status_code == 201, created.text
        listed = client.get(_url(project), params=_src(project))
    assert password not in created.text and password not in listed.text
    assert created.json()["has_credentials"] is True
    assert "password" not in created.json()["config"]
    db = sqlite3.connect(tmp_path / "server.db")
    # The secret lives with the connection only, encrypted; the source keeps none.
    assert db.execute("SELECT secret FROM sources").fetchone() == (None,)
    (secret,) = db.execute("SELECT ciphertext FROM connection_credentials").fetchone()
    (config,) = db.execute("SELECT config FROM connections").fetchone()
    assert secret and password not in secret and password not in config


def test_a_project_that_does_not_exist_is_404_and_nothing_lands_in_the_root(app, project):
    with _client(app) as client:
        listed = client.get("/api/projects/nope/sources", params=_src(project))
        uploaded = client.post(
            "/api/projects/nope/sources/uploads",
            params={**_src(project), "filename": "a.csv"},
            content=SALES,
            headers={"content-type": "application/octet-stream"},
        )
        understood = client.get("/api/projects/nope/understand/datasets", params=_src(project))
        asked = client.get("/api/projects/nope/analyst/vocabulary", params=_src(project))
    assert listed.status_code == 404, listed.text
    assert uploaded.status_code == 404, uploaded.text
    assert understood.status_code == 404, understood.text
    assert asked.status_code == 404, asked.text
    assert not (project / ".ducta" / "uploads").exists()


def test_an_upload_being_imported_is_not_purged_when_it_expires(tmp_path):
    import os

    from ducta_server.connect import importer
    from ducta_server.server.routes import sources

    base = tmp_path / importer.UPLOADS_DIR
    importing, idle = base / "a", base / "b"
    for directory in (importing, idle):
        directory.mkdir(parents=True)
    (importing / sources._IMPORTING).touch()
    old = 0  # the epoch: long past the time to live
    for directory in (importing, idle):
        os.utime(directory, (old, old))
    sources._purge_old_uploads(tmp_path)
    assert importing.exists() and not idle.exists()


# ── declared keys, explore, engine ──────────────────────────────────────────


@pytest.fixture
def keyed_db(project) -> str:
    path = project / "keyed.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute(
            "CREATE TABLE orders (id INTEGER PRIMARY KEY, "
            "customer_id INTEGER REFERENCES customers(id), amount REAL)"
        )
        conn.executemany("INSERT INTO customers VALUES (?, ?)", [(i, f"c{i}") for i in range(10)])
        conn.executemany(
            "INSERT INTO orders VALUES (?, ?, ?)", [(i, i % 10, i * 2.0) for i in range(60)]
        )
    return "keyed.db"


def test_declared_keys_are_explored_imported_and_suggested_as_relationships(app, project, keyed_db):
    with _client(app) as client:
        kinds = [
            c["kind"] for c in client.get(_url(project, "/connectors"), params=_src(project)).json()
        ]
        assert {"postgresql", "sqlite"} <= set(kinds)

        sid = client.post(
            _url(project, "/databases"),
            params=_src(project),
            json={"name": "Keyed", "connection": {"kind": "sqlite", "path": keyed_db}},
        ).json()["id"]
        described = client.get(
            _url(project, f"/{sid}/tables/describe"), params={**_src(project), "table": "orders"}
        ).json()
        assert described["primary_key"] == ["id"]
        assert described["foreign_keys"][0]["references"]["table"] == "customers"

        explored = client.post(
            _url(project, f"/{sid}/tables/explore"),
            params=_src(project),
            json={"table": "orders", "rows": 25},
        )
        assert explored.status_code == 200, explored.text
        body = explored.json()
        assert body["on_sample"] and body["sample"]["rows"] == 25
        assert body["profile"]["row_count"] == 25

        # Imported one at a time: the first table stays listed with its keys.
        for table in ("customers", "orders"):
            assert (
                client.post(
                    _url(project, f"/{sid}/import"),
                    params=_src(project),
                    json={"tables": [{"table": table}]},
                ).status_code
                == 202
            )
        done = client.get(_url(project, f"/{sid}"), params=_src(project)).json()
        assert {t["dataset"] for t in done["details"]["tables"]} == {
            "sources.keyed.customers",
            "sources.keyed.orders",
        }

        for dataset in ("sources.keyed.customers", "sources.keyed.orders"):
            profiled = client.post(
                f"/api/projects/proj/understand/datasets/{dataset}/profile", params=_src(project)
            )
            assert profiled.status_code in (200, 201), profiled.text
        found = client.post("/api/projects/proj/understand/discover", params=_src(project)).json()
        declared = [r for r in found["relationships"] if r["origin"] == "database"]
        assert len(declared) == 1, found["relationships"]
        assert declared[0]["from_dataset"] == "sources.keyed.orders"
        assert declared[0]["to_dataset"] == "sources.keyed.customers"
        assert declared[0]["status"] == "suggested"  # a person still confirms it
        assert found["keys"]["sources.keyed.orders"][0]["confidence"] == 1.0


def test_the_engine_is_advised_and_only_a_configurer_changes_it(app, project):
    with _client(app) as client:
        advice = client.get(_url(project, "/engine"), params=_src(project)).json()
        # The template ships pipelines: advised, never switched on its own.
        assert advice["has_pipelines"] and advice["current"] == "spark"
        assert advice["recommended"] in ("pandas", "spark") and advice["reasons"]
    with _client(app, "viewer") as client:
        refused = client.put(
            _url(project, "/engine"), params=_src(project), json={"engine": "pandas"}
        )
        assert refused.status_code == 403
    with _client(app) as client:
        changed = client.put(
            _url(project, "/engine"), params=_src(project), json={"engine": "pandas"}
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["current"] == "pandas" and changed.json()["chosen_explicitly"]
        bad = client.put(_url(project, "/engine"), params=_src(project), json={"engine": "duckdb"})
        assert bad.status_code == 422


# ── managing sources: usage, removal with data, duplicates, temporary ───────


def _import_csv(client: TestClient, project: Path, name: str, data: bytes = SALES, **extra):
    up = _upload(client, project, f"{name}.csv", data)
    assert up.status_code == 201, up.text
    imported = client.post(
        _url(project, f"/uploads/{up.json()['upload_id']}/import"),
        params=_src(project),
        json={"name": name, **extra},
    )
    assert imported.status_code == 202, imported.text
    source = client.get(_url(project, f"/{imported.json()['id']}"), params=_src(project))
    return up.json(), source.json()


def _read_in_a_pipeline(client: TestClient, project: Path, dataset: str) -> None:
    made = client.post(
        "/api/projects/proj/pipelines",
        params=_src(project),
        json={"name": "silver.uses", "spec": {"nodes": []}},
    )
    assert made.status_code in (200, 201), made.text
    ops = client.post(
        "/api/projects/proj/pipelines/silver.uses/ops",
        params=_src(project),
        json={
            "ops": [{"op": "add_node", "node": "silver.reader", "run": "src.silver:reader",
                     "inputs": {"sales": dataset}, "outputs": ["silver.sales.clean"]}],
            "new_datasets": {"silver.sales.clean": {}},
        },
    )  # fmt: skip
    assert ops.status_code == 200, ops.text


def test_a_source_says_which_nodes_read_its_data(app, project):
    with _client(app) as client:
        _, source = _import_csv(client, project, "Sales")
        assert source["used_by"] == [] and source["expires_at"] is None
        _read_in_a_pipeline(client, project, "sources.sales")
        listed = client.get(_url(project), params=_src(project)).json()
        assert listed[0]["used_by"] == [
            {"dataset": "sources.sales", "pipeline": "silver.uses", "node": "silver.reader"}
        ]


def test_removing_an_unused_source_with_its_data_clears_the_catalog_and_the_files(app, project):
    from ducta_server.connect import importer

    with _client(app) as client:
        _, source = _import_csv(client, project, "Sales")
        folder = project / "data" / "sources" / "sales"
        assert folder.is_dir()
        gone = client.delete(
            _url(project, f"/{source['id']}"), params={**_src(project), "data": "delete"}
        )
        assert gone.status_code == 204, gone.text
        assert client.get(_url(project), params=_src(project)).json() == []
    assert not folder.exists()
    assert "sources.sales" not in importer.store_for(project).project().catalog


def test_data_a_node_reads_is_not_deleted_with_its_source(app, project):
    from ducta_server.connect import importer

    with _client(app) as client:
        _, source = _import_csv(client, project, "Sales")
        _read_in_a_pipeline(client, project, "sources.sales")
        refused = client.delete(
            _url(project, f"/{source['id']}"), params={**_src(project), "data": "delete"}
        )
        assert refused.status_code == 409
        assert "silver.uses › silver.reader" in refused.text
        # Still there: nothing changed.
        assert [s["id"] for s in client.get(_url(project), params=_src(project)).json()] == [
            source["id"]
        ]
        kept = client.delete(_url(project, f"/{source['id']}"), params=_src(project))
        assert kept.status_code == 204
    assert (project / "data" / "sources" / "sales").is_dir()
    assert "sources.sales" in importer.store_for(project).project().catalog


def test_the_same_file_again_is_flagged_and_can_replace_its_source(app, project):
    with _client(app) as client:
        _, first = _import_csv(client, project, "Sales")
        again = _upload(client, project, "copy of sales.csv", SALES)
        assert again.json()["duplicate_of"] == {"id": first["id"], "name": "Sales"}
        other = _upload(client, project, "other.csv", SALES + b"3;Eva;1;2026-01-04\n")
        assert other.json()["duplicate_of"] is None

        replaced = client.post(
            _url(project, f"/uploads/{other.json()['upload_id']}/import"),
            params=_src(project),
            json={"name": "Sales", "replace": first["id"]},
        )
        assert replaced.status_code == 202, replaced.text
        listed = client.get(_url(project), params=_src(project)).json()
        assert [(s["id"], s["slug"], s["details"]["rows"]) for s in listed] == [
            (first["id"], "sales", 3)
        ]


def test_a_temporary_source_says_when_it_expires(app, project):
    from datetime import datetime, timedelta, timezone

    with _client(app) as client:
        _, source = _import_csv(client, project, "Scratch", temporary_days=7)
    expires = datetime.fromisoformat(source["expires_at"].replace("Z", "+00:00"))
    assert timedelta(days=6) < expires - datetime.now(timezone.utc) <= timedelta(days=7)
