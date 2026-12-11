"""Connections managed apart from projects (ADR 0003): personal and organization,
grants, scoped bindings, credential versions, life cycle and the access log."""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from ducta_server.server.dependencies import get_current_user
from ducta_server.server.models.auth import User


@pytest.fixture
def project(tmp_path, monkeypatch):
    from ducta.console.templates import TemplateGenerator, TemplateType

    monkeypatch.chdir(tmp_path)
    root = tmp_path / "proj"
    TemplateGenerator(root).generate_project(TemplateType.MEDALLION_BASIC, "proj")
    with sqlite3.connect(root / "erp.db") as conn:
        conn.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, amount REAL)")
        conn.execute("CREATE TABLE salaries (id INTEGER PRIMARY KEY, salary REAL)")
        conn.executemany("INSERT INTO orders VALUES (?, ?)", [(i, i * 1.5) for i in range(10)])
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


USERS = {
    "admin": User(id="admin", username="admin", email="a@x", roles=["admin"]),
    "dev": User(id="dev", username="dev", email="d@x", roles=["developer"]),
    "dev2": User(id="dev2", username="dev2", email="d2@x", roles=["developer"]),
}


def as_(app, who):
    app.dependency_overrides[get_current_user] = lambda: USERS[who]


@pytest.fixture
def client(app, project):
    with TestClient(app) as c:

        async def seed():
            from ducta_server.server.db.stores.user_store import get_db_user_store

            for name in ("dev", "dev2"):
                user = await get_db_user_store().create_user(
                    name, "a-long-password-1", ["developer"], f"{name}@x"
                )
                USERS[name] = USERS[name].model_copy(update={"id": user.id})

        c.portal.call(seed)
        yield c


def _src(project):
    return {"source": str(project)}


SQLITE = {"name": "ERP", "kind": "sqlite", "config": {"path": "erp.db"}}


def test_a_personal_connection_is_its_owners_only(app, client, project):
    as_(app, "dev")
    made = client.post("/api/connections", params=_src(project), json=SQLITE)
    assert made.status_code == 201, made.text
    cid = made.json()["id"]
    assert [c["id"] for c in client.get("/api/connections", params=_src(project)).json()] == [cid]
    assert (
        client.put(
            f"/api/connections/{cid}/grants/dev2", params=_src(project), json={"permission": "use"}
        ).status_code
        == 409
    )
    as_(app, "dev2")
    assert client.get("/api/connections", params=_src(project)).json() == []
    assert client.get(f"/api/connections/{cid}", params=_src(project)).status_code == 404
    assert client.post("/api/projects/proj/sources/bind", params=_src(project),
                       json={"connection_id": cid, "name": "erp"}).status_code == 404  # fmt: skip
    as_(app, "dev")
    assert client.post("/api/connections", params=_src(project),
                       json={**SQLITE, "scope": "organization"}).status_code == 403  # fmt: skip


def test_an_organization_connection_is_granted_bound_in_scope_and_logged(app, client, project):
    as_(app, "admin")
    cid = client.post(
        "/api/connections", params=_src(project), json={**SQLITE, "scope": "organization"}
    ).json()["id"]
    assert client.put(f"/api/connections/{cid}/grants/dev2", params=_src(project),
                      json={"permission": "use"}).status_code == 200  # fmt: skip

    as_(app, "dev2")
    assert client.get(f"/api/connections/{cid}", params=_src(project)).json()["access"] == "use"
    bound = client.post("/api/projects/proj/sources/bind", params=_src(project),
                        json={"connection_id": cid, "name": "erp", "scope": {"tables": ["orders"]}})  # fmt: skip
    assert bound.status_code == 201, bound.text
    sid = bound.json()["id"]
    tables = client.get(f"/api/projects/proj/sources/{sid}/tables", params=_src(project)).json()
    assert [t["name"] for t in tables] == ["orders"]  # salaries is outside the scope
    rows = client.get(
        f"/api/projects/proj/sources/{sid}/tables/preview",
        params={**_src(project), "table": "orders"},
    )
    assert rows.status_code == 200 and rows.json()["total_rows"] == 10
    outside = client.get(
        f"/api/projects/proj/sources/{sid}/tables/preview",
        params={**_src(project), "table": "salaries"},
    )
    assert outside.status_code == 403

    log = client.get("/api/projects/proj/sources/access-log", params=_src(project)).json()
    assert {(e["action"], e["ref"], e["username"]) for e in log} >= {
        ("preview", "orders", "dev2"),
        ("browse", None, "dev2"),
    }

    as_(app, "admin")
    assert (
        client.post(f"/api/connections/{cid}/suspend", params=_src(project)).json()["status"]
        == "suspended"
    )
    as_(app, "dev2")
    assert (
        client.get(f"/api/projects/proj/sources/{sid}/tables", params=_src(project)).status_code
        == 409
    )
    as_(app, "admin")
    client.post(f"/api/connections/{cid}/resume", params=_src(project))
    assert (
        client.post(f"/api/connections/{cid}/retire", params=_src(project)).status_code == 409
    )  # still bound
    as_(app, "dev2")
    assert (
        client.delete(f"/api/projects/proj/sources/{sid}", params=_src(project)).status_code == 204
    )
    as_(app, "admin")
    assert (
        client.post(f"/api/connections/{cid}/retire", params=_src(project)).json()["status"]
        == "retired"
    )


def test_credentials_are_versioned_and_the_previous_one_kept_until_destroyed(app, client, project):
    as_(app, "dev")
    cid = client.post("/api/connections", params=_src(project), json=SQLITE).json()["id"]
    assert (
        client.post(
            f"/api/connections/{cid}/credentials", params=_src(project), json={"credentials": {}}
        ).json()["version"]
        == 1
    )
    assert (
        client.post(
            f"/api/connections/{cid}/credentials", params=_src(project), json={"credentials": {}}
        ).json()["version"]
        == 2
    )
    versions = client.get(f"/api/connections/{cid}", params=_src(project)).json()["credentials"]
    assert [(v["version"], v["status"]) for v in versions] == [(1, "previous"), (2, "active")]
    assert (
        client.post(
            f"/api/connections/{cid}/credentials/destroy-previous", params=_src(project)
        ).json()["destroyed"]
        == 1
    )


def test_a_per_user_connection_needs_each_persons_own_credential(app, client, project):
    as_(app, "admin")
    cid = client.post("/api/connections", params=_src(project),
                      json={**SQLITE, "scope": "organization", "credential_mode": "per_user"}).json()["id"]  # fmt: skip
    client.put(
        f"/api/connections/{cid}/grants/dev2", params=_src(project), json={"permission": "use"}
    )
    as_(app, "dev2")
    sid = client.post("/api/projects/proj/sources/bind", params=_src(project),
                      json={"connection_id": cid, "name": "erp"}).json()["id"]  # fmt: skip
    refused = client.get(f"/api/projects/proj/sources/{sid}/schemas", params=_src(project))
    assert refused.status_code == 409 and "add yours" in refused.text
    assert client.post(f"/api/connections/{cid}/credentials", params=_src(project),
                       json={"credentials": {}, "mine": True}).status_code == 200  # fmt: skip
    assert (
        client.get(f"/api/projects/proj/sources/{sid}/schemas", params=_src(project)).status_code
        == 200
    )


def test_the_shortcut_still_adds_a_database_and_makes_a_personal_connection(app, client, project):
    as_(app, "dev")
    made = client.post("/api/projects/proj/sources/databases", params=_src(project),
                       json={"name": "Shop", "connection": {"kind": "sqlite", "path": "erp.db"}})  # fmt: skip
    assert made.status_code == 201 and made.json()["connection_id"]
    conns = client.get("/api/connections", params=_src(project)).json()
    assert conns[0]["scope"] == "personal" and conns[0]["owner"] == "dev"
