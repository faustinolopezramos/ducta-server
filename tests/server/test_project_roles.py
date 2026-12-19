"""Per-project roles: a role in one project, nothing in another."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ducta_server.server.dependencies import get_current_user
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


def _members_app(app):
    ana = User(id="u1", username="ana", email="a@x", roles=["member"],
               project_roles={"sales": ["developer"]})  # fmt: skip
    app.dependency_overrides[get_current_user] = lambda: ana
    return TestClient(app, base_url="http://localhost")


@pytest.mark.parametrize(
    "where",
    [
        {"project": "sales"},  # a parameter the file routes do not read
        {"project_id": "sales"},
    ],
)
def test_a_project_role_does_not_reach_another_project(app, workspace, where):
    """Review 2026-12-12: `?project=<mine>` let a project's developer write, read and
    delete files of every other project."""
    root = str(workspace)
    with _members_app(app) as client:
        target = "projects/finance/src/evil.py"
        put = client.put("/api/workspace/files/content", params={"source": root, **where},
                         json={"path": target, "content": "x = 1"})  # fmt: skip
        assert put.status_code == 403
        assert not (workspace / target).exists()
        finance = str(workspace / "projects" / "finance")
        read = client.get("/api/workspace/files/content",
                          params={"source": finance, **where, "path": "ducta.yaml"})  # fmt: skip
        assert read.status_code == 403
        for path in ("/api/nodes", "/api/executions"):
            assert client.get(path, params={"source": finance, **where}).status_code == 403
        # The whole workspace is no project of hers, whatever the request says.
        assert client.get("/api/nodes", params={"source": root, **where}).status_code == 403


def test_a_project_role_works_on_its_own_project(app, workspace):
    root = str(workspace)
    with _members_app(app) as client:
        own = "projects/sales/src/mine.py"
        put = client.put("/api/workspace/files/content", params={"source": root},
                         json={"path": own, "content": "x = 1"})  # fmt: skip
        assert put.status_code == 204, put.text
        sales = str(workspace / "projects" / "sales")
        assert client.get("/api/nodes", params={"source": sales}).status_code == 200
        assert (
            client.get(
                "/api/executions", params={"source": root, "project_id": "sales"}
            ).status_code
            == 200
        )
        # A path into another project, next to her own: no single project.
        mixed = client.post("/api/git/stage", params={"source": root},
                            json={"paths": [own, "projects/finance/ducta.yaml"]})  # fmt: skip
        assert mixed.status_code == 403
        # Git is the whole workspace's: no project role grants it.
        assert client.get("/api/git/status", params={"source": sales}).status_code == 403


def test_me_says_what_each_project_role_allows(app, workspace):
    with _members_app(app) as client:
        me = client.get("/api/auth/me").json()
    assert "pipeline.write" in me["project_permissions_by_id"]["sales"]
    assert "git.write" not in me["project_permissions_by_id"]["sales"]
    assert "pipeline.write" not in me["permissions"]


def test_a_project_role_reads_its_own_projects_runs_by_id(app, workspace, monkeypatch):
    """Review 2026-12-12: a member who ran a pipeline in their project got 403 on
    ``/executions/{id}``: the check named no project."""
    from datetime import datetime, timezone

    from ducta_server.server.models.execution import ExecutionResponse, ExecutionStatus

    def record(execution_id, project):
        return ExecutionResponse(id=execution_id, pipeline_name="etl", user_id="u1",
                                 project_id=project, env="dev", status=ExecutionStatus.SUCCESS,
                                 started_at=datetime.now(timezone.utc))  # fmt: skip

    with _members_app(app) as client:
        manager = app.state.execution_manager

        async def load(execution_id, user_id=None):
            return record(execution_id, {"run-s": "sales", "run-f": "finance"}[execution_id])

        monkeypatch.setattr(manager, "load_execution", load)
        root = {"source": str(workspace)}
        assert client.get("/api/executions/run-s", params=root).status_code == 200
        assert client.get("/api/executions/run-f", params=root).status_code == 403
