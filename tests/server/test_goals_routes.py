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
    from ducta import TemplateGenerator, TemplateType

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
        {"derive": {"double": "amount * 2", "contact": "upper(email)"}},
        {"rename": {"email": "correo"}},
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
    assert out["steps"][1]["columns"] == ["id", "amount", "email", "double", "contact"]
    assert all(r["email"] != "a@x" for r in out["steps"][1]["rows"])  # personal data masked
    # Review 2026-12-12: renamed or derived, the values still showed.
    shown = str(out["steps"][1]["rows"]) + str(out["steps"][2]["rows"])
    assert "@X" not in shown.upper(), shown
    assert "ghost" in out["steps"][3]["error"]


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


# ── "Try with real data", and whose model each step uses ────────────────────

TRY_INTENT = """\
intent: 1
want: Amount per store.
from: [sales]
produces: gold.shop.per_store
grain: [store]
columns:
  store: {type: string, not_null: true}
  total_amount: {type: double, max: 25, tolerance: 0.01}
examples:
  - name: amounts add up
    given:
      sales:
        - {sale_id: 1, store: A, clerk: ann, amount: 5.0}
        - {sale_id: 2, store: A, clerk: bob, amount: 2.0}
        - {sale_id: 3, store: B, clerk: ann, amount: 1.0}
    expect:
      - {store: A, total_amount: 7.0}
      - {store: B, total_amount: 1.0}
"""


def _with_sales(project, goals, monkeypatch, intent, pii="clerk"):
    root = project
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "sales.csv").write_text(
        "sale_id,store,clerk,amount\n1,N,ann,10\n2,N,bob,20\n3,S,ann,4\n4,,ann,1\n"
    )
    catalog = root / "catalog.yaml"
    before = catalog.read_text() if catalog.is_file() else ""
    catalog.write_text(
        before + "\nsales:\n  format: csv\n  path: data/sales.csv\n"
        f"  options: {{header: true, inferSchema: true}}\n  metadata: {{pii: [{pii}]}}\n"
    )
    fakes = dict(goals.SPECIALIST_REGISTRY)
    fakes["interpreter"] = Fake(
        "interpreter", {"ok": True, "problems": [], "files": {"intents/per_store.intent.yaml": intent}}
    )  # fmt: skip
    monkeypatch.setattr(goals, "SPECIALIST_REGISTRY", fakes)


def _goal_at_the_first_gate(client, src):
    gid = client.post("/api/projects/proj/goals", params=src,
                      json={"request": "amount per store"}).json()["id"]  # fmt: skip
    client.post(f"/api/projects/proj/goals/{gid}/advance", params=src)
    return gid


def test_the_result_wanted_is_shown_on_the_real_rows(app, project, monkeypatch):
    from ducta_server.server.routes import goals

    _with_sales(project, goals, monkeypatch, TRY_INTENT)
    src = {"source": str(project)}
    with _client(app) as client:
        gid = _goal_at_the_first_gate(client, src)
        tried = client.post(f"/api/projects/proj/goals/{gid}/try", params=src, json={})
        assert tried.status_code == 200, tried.text
        body = tried.json()
        assert body["ok"] and body["total"] == 3 and not body["sampled"]
        assert {r["store"]: r["total_amount"] for r in body["rows"]} == {
            "N": 30.0,
            "S": 4.0,
            None: 1.0,
        }
        assert body["sources"] == [{"dataset": "sales", "rows": 4, "total": 4}]
        assert body["concerns"] == [
            "store is empty in 1 row(s), and the result says it never is",
            "total_amount is above 25 in 1 row(s)",
        ]
        # Nothing was built, and the goal still waits for the person.
        assert not list(project.rglob("*per_store*"))
        timeline = client.get(f"/api/projects/proj/goals/{gid}", params=src).json()
        assert timeline["waiting_for"]["gate"] == "intent_accepted"


def test_a_result_made_of_personal_data_is_not_shown_to_who_may_not_see_it(
    app, project, monkeypatch
):
    from ducta_server.server.routes import goals

    _with_sales(project, goals, monkeypatch, TRY_INTENT, pii="store")
    src = {"source": str(project)}
    with _client(app, "developer") as client:
        gid = _goal_at_the_first_gate(client, src)
        assert (
            client.post(f"/api/projects/proj/goals/{gid}/try", params=src, json={}).status_code
            == 200
        )
    with _client(app, "viewer") as client:
        refused = client.post(f"/api/projects/proj/goals/{gid}/try", params=src, json={})
        assert refused.status_code == 403 and "store hold(s) personal data" in refused.text


def test_a_result_the_examples_do_not_settle_says_so(app, project, monkeypatch):
    from ducta_server.server.routes import goals

    odd = TRY_INTENT.replace("total_amount: 7.0}", "total_amount: 123.0}")
    _with_sales(project, goals, monkeypatch, odd)
    src = {"source": str(project)}
    with _client(app) as client:
        gid = _goal_at_the_first_gate(client, src)
        body = client.post(f"/api/projects/proj/goals/{gid}/try", params=src, json={}).json()
        assert body["ok"] is False and "do not say how to compute" in body["reason"]


def test_each_step_uses_its_own_model_and_the_director_obeys_the_project(tmp_path, monkeypatch):
    from ducta_server.server.routes import goals

    monkeypatch.setenv("DUCTA_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    for var in ("DUCTA_AI_PROVIDER", "DUCTA_AI_MODEL", "DUCTA_AI_BASE_URL"):
        monkeypatch.delenv(var, raising=False)
    from ducta_server.ai.config import config_path

    config_path().parent.mkdir(parents=True, exist_ok=True)
    config_path().write_text(
        'provider = "ollama"\nmodel = "small"\n[steps.configure]\nmodel = "large"\n'
    )
    assert goals._provider_for("interpret", tmp_path).config.model == "small"
    assert goals._provider_for("configure", tmp_path).config.model == "large"
    (tmp_path / "ducta.yaml").write_text("name: x\n")
    assert goals._director_provider(tmp_path) is not None
    (tmp_path / "ducta.yaml").write_text("name: x\nserver: {ai: {enabled: false}}\n")
    assert goals._director_provider(tmp_path) is None
