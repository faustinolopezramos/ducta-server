"""The `/api/ingestion/connections` routes on a real project.

Creating and deleting from here are retired (ADR 0003 §4: one connection system, no
secret on disk): they answer 410 and say where to go. A project made before keeps its
``sources.yaml`` and ``.env`` (made here through Ducta's own service); the read routes
still describe them, and no read route returns a credential. Connectivity is decided by ``JDBCConnector.test_connection``,
replaced here so no database (and no Spark) is needed.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

PASSWORD = "s3cret-Pa55"


def _conn(**overrides):
    body = {
        "name": "warehouse",
        "type": "postgresql",
        "host": "db.internal",
        "port": 5432,
        "database": "sales",
        "username": "reader",
        "password": PASSWORD,
    }
    body.update(overrides)
    return body


@pytest.fixture
def project(tmp_path, monkeypatch):
    from ducta.console.templates import TemplateGenerator, TemplateType

    monkeypatch.chdir(tmp_path)
    for var in ("WAREHOUSE_USER", "WAREHOUSE_PASSWORD"):
        monkeypatch.delenv(var, raising=False)
    root = tmp_path / "proj"
    TemplateGenerator(root).generate_project(TemplateType.MEDALLION_BASIC, "proj")
    return root


@pytest.fixture
def answers(monkeypatch):
    """What the database "answers" to a connection test: True, False or None."""
    from ducta.gate.gateway.connector import JDBCConnector

    state = {"result": True, "tested": []}

    def fake_test(self, timeout_seconds=10):
        state["tested"].append((self.host, self.port))
        return state["result"]

    monkeypatch.setattr(JDBCConnector, "test_connection", fake_test)
    return state


def _existing(project, **overrides):
    """A connection a project made before: Ducta's own service writes sources.yaml and .env."""
    from ducta.setting.connections import ConnectionSpec, IngestionService

    body = _conn(**overrides)
    spec = ConnectionSpec(body["name"], body["type"], body["host"], body["port"], body["database"],
                          body["username"], body["password"])  # fmt: skip
    return IngestionService(project).create_connection(spec, overwrite=True)


@pytest.fixture
def api(project) -> TestClient:
    from ducta_server.server.main import create_app

    class _NoRuns:
        def list_executions_paginated(self, **kwargs):
            return [], 0

    app = create_app()
    app.state.execution_manager = _NoRuns()  # the lifespan (which builds the real one) does not run
    client = TestClient(app)
    client.params = {"source": str(project)}  # type: ignore[assignment]
    return client


class TestCreateReadDelete:
    def test_existing_connections_are_listed_and_no_credential_comes_back(self, api, project):
        _existing(project)
        listed = api.get("/api/ingestion/connections")
        assert [c["name"] for c in listed.json()["connections"]] == ["warehouse"]
        one = api.get("/api/ingestion/connections/warehouse")
        assert (one.json()["host"], one.json()["port"]) == ("db.internal", 5432)
        for response in (listed, one):
            assert PASSWORD not in response.text

    def test_credentials_say_where_not_what(self, api, project):
        _existing(project)
        body = api.get("/api/ingestion/connections/warehouse/credentials").json()
        assert {v["name"]: v["where"] for v in body["variables"]} == {
            "WAREHOUSE_USER": ".env",
            "WAREHOUSE_PASSWORD": ".env",
        }
        assert PASSWORD not in str(body)

    def test_creating_and_deleting_here_are_retired_and_say_where_to_go(self, api, project):
        created = api.post("/api/ingestion/connections", json=_conn())
        assert created.status_code == 410 and "/api/connections" in created.text
        assert not (project / ".env").exists() or PASSWORD not in (project / ".env").read_text()
        _existing(project)
        assert api.delete("/api/ingestion/connections/warehouse").status_code == 410
        assert api.get("/api/ingestion/connections/warehouse").status_code == 200


class TestConnectivity:
    def test_a_saved_connection_is_tested_with_its_stored_settings(self, api, answers, project):
        _existing(project)
        body = api.post("/api/ingestion/connections/warehouse/test").json()
        assert body == {"ok": True, "message": "Connection verified"}
        assert answers["tested"] == [("db.internal", 5432)]

    def test_a_refused_connection_says_failed(self, api, answers, project):
        answers["result"] = False
        _existing(project)
        body = api.post("/api/ingestion/connections/warehouse/test").json()
        assert body["ok"] is False and body["message"].startswith("Connection failed")

    def test_an_unknown_saved_connection_is_404(self, api, answers):
        assert api.post("/api/ingestion/connections/ghost/test").status_code == 404

    def test_an_unsaved_spec(self, api, answers, project):
        answers["result"] = None
        spec = {k: v for k, v in _conn().items() if k != "name"}
        body = api.post("/api/ingestion/connections/test", json=spec).json()
        assert body["ok"] is False and body["message"].startswith("Not verified")
        assert not (project / ".env").exists() or PASSWORD not in (project / ".env").read_text()

    def test_an_unsaved_invalid_spec_is_422(self, api, answers):
        spec = {k: v for k, v in _conn(type="nosql").items() if k != "name"}
        assert api.post("/api/ingestion/connections/test", json=spec).status_code == 422
        assert answers["tested"] == []


class TestUsage:
    def test_pipelines_whose_code_names_the_connection(self, api, project):
        _existing(project)
        etl = project / "pipelines" / "etl.py"
        etl.write_text(
            etl.read_text(encoding="utf-8") + '\n# reads ConnectionManager().get("warehouse")\n',
            encoding="utf-8",
        )

        body = api.get("/api/ingestion/connections/warehouse/usage").json()
        assert body == {"pipelines": ["etl"], "executions": []}


def test_a_viewer_reads_but_cannot_create_or_probe(api, answers, project):
    from ducta_server.server.dependencies import get_current_user
    from ducta_server.server.models.auth import User

    _existing(project)
    api.app.dependency_overrides[get_current_user] = lambda: User(
        id="v", username="v", email="v@example.com", roles=["viewer"]
    )
    assert api.get("/api/ingestion/connections").status_code == 200
    assert api.post("/api/ingestion/connections", json=_conn(name="other")).status_code == 403
    spec = {k: v for k, v in _conn().items() if k != "name"}
    assert api.post("/api/ingestion/connections/test", json=spec).status_code == 403
    assert answers["tested"] == []
