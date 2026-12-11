"""Goals over the API: the ledger in the server's database, gates by permission."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ducta_server.agents.base import Result
from ducta_server.server.dependencies import get_current_user
from ducta_server.server.models.auth import User


def _user(role: str) -> User:
    return User(id=f"u-{role}", username=role, email=f"{role}@example.com", roles=[role])


class Fake:
    uses_model = False

    def __init__(self, name, body):
        self.name, self.description, self.body = name, name, body

    def run(self, context):
        return Result(body=self.body, summary=self.name)


@pytest.fixture
def project(tmp_path, monkeypatch):
    from ducta.console.templates import TemplateGenerator, TemplateType

    monkeypatch.chdir(tmp_path)
    root = tmp_path / "proj"
    TemplateGenerator(root).generate_project(TemplateType.MEDALLION_BASIC, "proj")
    return root


@pytest.fixture
def app(tmp_path, monkeypatch):
    from ducta_server.server.config import get_settings
    from ducta_server.server.db import engine as engine_module
    from ducta_server.server.db import migrate as migrate_module
    from ducta_server.server.db import session as session_module
    from ducta_server.server.main import create_app
    from ducta_server.server.routes import goals

    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'server.db'}")
    monkeypatch.setattr(engine_module, "_engine", None)
    monkeypatch.setattr(session_module, "_session_factory", None)
    monkeypatch.setattr(migrate_module, "_migrations_run", False)
    fakes = {
        "explorer": Fake("explorer", {"datasets": {"sources.x": {"columns": []}}}),
        "interpreter": Fake("interpreter", {"ok": True, "files": {"intents/a.intent.yaml": "x"}}),
        "architect": Fake("architect", {"ok": True, "blueprint": {"pipelines": {"p": {}}}}),
    }
    monkeypatch.setattr(goals, "SPECIALIST_REGISTRY", fakes)
    monkeypatch.setattr(goals, "ACTIONS", {k: (lambda root, goal, a: {"done": True})
                                           for k in ("apply_intent", "apply_stage_plan", "certify_run")})  # fmt: skip
    monkeypatch.setattr(goals, "PROVIDER", lambda: None)
    get_settings.cache_clear()
    yield create_app()
    get_settings.cache_clear()


def _client(app, role="developer"):
    app.dependency_overrides[get_current_user] = lambda: _user(role)
    return TestClient(app)


def test_a_goal_runs_to_its_gate_and_a_person_decides(app, project):
    src = {"source": str(project)}
    with _client(app) as client:
        journey = client.get("/api/projects/agents/journey", params=src).json()
        assert [g["name"] for g in journey["gates"]] == [
            "intent_accepted",
            "design_approved",
            "certified",
        ]
        made = client.post(
            "/api/projects/proj/goals", params=src, json={"request": "daily sales per store"}
        )
        assert made.status_code == 201, made.text
        gid = made.json()["id"]
        assert client.post(f"/api/projects/proj/goals/{gid}/advance", params=src).status_code == 202
        timeline = client.get(f"/api/projects/proj/goals/{gid}", params=src).json()
        assert timeline["goal"]["state"] == "intent_drafted"
        assert timeline["waiting_for"]["gate"] == "intent_accepted"
        assert [t["move"] for t in timeline["tasks"]] == ["explore", "interpret"]
        assert [a["kind"] for a in timeline["artifacts"]] == ["request", "source_facts", "intent"]
        listed = client.get("/api/projects/proj/goals", params=src).json()
        assert [g["id"] for g in listed] == [gid]
    with _client(app, "viewer") as client:
        refused = client.post(f"/api/projects/proj/goals/{gid}/gates/intent_accepted", params=src,
                              json={"decision": "approved"})  # fmt: skip
        assert refused.status_code == 403
        assert (
            client.post(
                "/api/projects/proj/goals", params=src, json={"request": "x y z"}
            ).status_code
            == 403
        )
    with _client(app) as client:
        decided = client.post(f"/api/projects/proj/goals/{gid}/gates/intent_accepted", params=src,
                              json={"decision": "approved"})  # fmt: skip
        assert decided.status_code == 200, decided.text
        assert decided.json()["goal"]["state"] == "intent_accepted"
        again = client.post(f"/api/projects/proj/goals/{gid}/gates/intent_accepted", params=src,
                            json={"decision": "approved"})  # fmt: skip
        assert again.status_code == 409
        timeline = client.get(f"/api/projects/proj/goals/{gid}", params=src).json()
        assert timeline["decisions"][0]["person"]["username"] == "developer"
        assert client.get("/api/projects/proj/goals/nope", params=src).status_code == 404
        stopped = client.post(f"/api/projects/proj/goals/{gid}/stop", params=src).json()
        assert stopped["state"] == "stopped"


def test_stage_cards_show_each_step_on_sample_rows(app, project):
    import pandas as pd

    from ducta_server.projects.store.store import V2ProjectStore

    data = project / "data" / "sources" / "orders"
    data.mkdir(parents=True)
    pd.DataFrame(
        {"id": [1, 2, 3], "amount": [10.0, -1.0, 5.0], "email": ["a@x", "b@x", "c@x"]}
    ).to_parquet(data / "part-0.parquet", index=False)
    V2ProjectStore.detect(project).add_datasets(
        {
            "sources.orders": {
                "format": "parquet",
                "path": "data/sources/orders",
                "metadata": {"pii": ["email"]},
            }
        }
    )
    src = {"source": str(project)}
    steps = [
        {"filter": "amount >= 0"},
        {"derive": {"double": "amount * 2"}},
        {"filter": "ghost > 1"},
    ]
    with _client(app, "viewer") as client:  # no data.read.pii
        out = client.post("/api/projects/proj/stages/preview", params=src,
                          json={"inputs": {"orders": "sources.orders"}, "steps": steps}).json()  # fmt: skip
    assert out["input"]["total"] == 3
    assert (
        out["steps"][0]["sentence"] == "Keep the rows where amount >= 0."
        and out["steps"][0]["total"] == 2
    )
    assert out["steps"][1]["columns"] == ["id", "amount", "email", "double"]
    assert all(r["email"] != "a@x" for r in out["steps"][1]["rows"])  # personal data masked
    assert "ghost" in out["steps"][2]["error"]


def test_a_daily_quota_refuses_more_goals_and_says_why(app, project, monkeypatch):
    monkeypatch.setenv("DUCTA_QUOTA_GOALS_PER_DAY", "1")
    src = {"source": str(project)}
    with _client(app) as client:
        assert (
            client.post(
                "/api/projects/proj/goals", params=src, json={"request": "first goal"}
            ).status_code
            == 201
        )
        over = client.post("/api/projects/proj/goals", params=src, json={"request": "second goal"})
        assert over.status_code == 429, over.text
        assert "1 goals started of 1" in over.text
        got = client.get("/api/auth/quotas", params=src)
        assert got.status_code == 200, got.text
        mine = got.json()
        assert mine["goals"] == {"used": 1, "limit": 1} and mine["questions"]["limit"] is None
    with _client(app, "admin") as client:  # admins are not limited
        assert (
            client.post(
                "/api/projects/proj/goals", params=src, json={"request": "third goal"}
            ).status_code
            == 201
        )
