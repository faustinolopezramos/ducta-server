"""Per-project roles (ADR 0004 A): a role in one project, nothing in another."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ducta_server.server.dependencies import get_current_user, project_of_request
from ducta_server.server.models.auth import User


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    from ducta import TemplateGenerator, TemplateType

    monkeypatch.chdir(tmp_path)
    root = tmp_path / "ws"
    for name in ("sales", "finance"):
        TemplateGenerator(root / "projects" / name).generate_project(
            TemplateType.MEDALLION_BASIC, name
        )
    return root


@pytest.fixture
def app(tmp_path, monkeypatch):
    from ducta_server.server.config import get_settings
    from ducta_server.server.db import engine as engine_module
    from ducta_server.server.db import migrate as migrate_module
    from ducta_server.server.db import session as session_module
    from ducta_server.server.main import create_app

    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'server.db'}")
    monkeypatch.setattr(engine_module, "_engine", None)
    monkeypatch.setattr(session_module, "_session_factory", None)
    monkeypatch.setattr(migrate_module, "_migrations_run", False)
    get_settings.cache_clear()
    yield create_app()
    get_settings.cache_clear()


def test_permissions_add_the_project_role_to_the_global_one():
    ana = User(
        id="a",
        username="ana",
        email="a@x",
        roles=["member"],
        project_roles={"sales": ["developer"]},
    )
    assert ana.has_permission("pipeline.write", "sales")
    assert not ana.has_permission("pipeline.write", "finance")
    assert not ana.has_permission("project.read")
    viewer = User(
        id="v", username="vic", email="v@x", roles=["viewer"], project_roles={"sales": ["operator"]}
    )
    assert viewer.has_permission("pipeline.read", "finance")  # the global role still counts
    assert viewer.has_permission("pipeline.execute", "sales") and not viewer.has_permission(
        "pipeline.execute", "finance"
    )


def test_the_project_of_a_request_is_read_from_its_path_query_or_file_path():
    class Req:
        def __init__(self, path=None, query=None):
            self.path_params, self.query_params = path or {}, query or {}

    assert project_of_request(Req({"project_id": "sales"})) == "sales"
    assert project_of_request(Req(query={"project": "finance"})) == "finance"
    assert project_of_request(Req(query={"path": "projects/sales/pipelines/etl.yaml"})) == "sales"
    assert project_of_request(Req(query={"path": "README.md"})) is None
    # Read as the file API resolves it: authorized where the file really is.
    assert project_of_request(Req(query={"path": "projects/A/../B/data.txt"})) == "B"
    assert project_of_request(Req(query={"path": "projects/A/.."})) is None


def test_a_member_sees_and_works_on_their_project_only(app, workspace):
    from ducta_server.server.db.stores.member_store import MemberStore
    from ducta_server.server.db.stores.user_store import get_db_user_store

    src = {"source": str(workspace)}
    admin = User(id="admin", username="admin", email="ad@x", roles=["admin"])
    app.dependency_overrides[get_current_user] = lambda: admin
    with TestClient(app) as client:
        refused = client.put(
            "/api/projects/sales/members/nobody", params=src, json={"role": "developer"}
        )
        assert refused.status_code == 404

    async def setup():
        user = await get_db_user_store().create_user(
            "ana", "a-long-password-1", ["member"], "ana@x"
        )
        await MemberStore().grant("sales", "ana", "developer", "admin")
        return user, await MemberStore().roles_of(user.id)

    with TestClient(app) as client:
        user, roles = client.portal.call(setup)
        assert roles == {"sales": ["developer"]}
        app.dependency_overrides[get_current_user] = lambda: admin
        listed = client.get("/api/projects/sales/members", params=src).json()
        assert listed["members"][0]["username"] == "ana" and "admin" not in listed["roles"]
        assert (
            client.put(
                "/api/projects/sales/members/ana", params=src, json={"role": "admin"}
            ).status_code
            == 400
        )

        ana = user.model_copy(update={"project_roles": roles})
        app.dependency_overrides[get_current_user] = lambda: ana
        projects = client.get("/api/projects", params=src).json()["projects"]
        assert [p["id"] for p in projects] == ["sales"]
        assert client.get("/api/projects/sales/members", params=src).status_code == 200
        assert client.get("/api/projects/finance/members", params=src).status_code == 403
        assert (
            client.put(
                "/api/projects/sales/members/ana", params=src, json={"role": "viewer"}
            ).status_code
            == 403
        )

        app.dependency_overrides[get_current_user] = lambda: admin
        assert client.delete("/api/projects/sales/members/ana", params=src).status_code == 204
        assert client.delete("/api/projects/sales/members/ana", params=src).status_code == 404
