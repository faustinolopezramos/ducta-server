"""From a request to certified results with no code written by a model: the real
explorer, stage configurator (scripted model), reviewer, runner and validator on the
sample project; a person approves each gate and certifies (ADR 0006 acceptance)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from ducta_server.agents.base import Result
from ducta_server.agents.ledger import MemoryLedger
from ducta_server.agents.runtime import GATE_ACTIONS, Runtime
from ducta_server.agents.specialists import SPECIALISTS
from ducta_server.ai.providers import Completion

pytest.importorskip("duckdb")
ANA = {"id": "u1", "username": "ana", "permissions": ["*"]}

INTENT = """\
intent: 1
want: Orders and amount per category, from clean orders.
from: [source_data]
produces: gold.sales.by_category
grain: [category]
columns:
  category: {type: string, not_null: true}
  order_count: {type: long, min: 1}
  total_amount: {type: double, min: 0, tolerance: 0.01}
examples:
  - name: duplicates and negative amounts do not count
    given:
      source_data:
        - {order_id: 1, category: toys, amount: 10.0, order_date: "2025-01-01"}
        - {order_id: 1, category: toys, amount: 10.0, order_date: "2025-01-01"}
        - {order_id: 2, category: toys, amount: -5.0, order_date: "2025-01-02"}
        - {order_id: 3, category: food, amount: 4.5, order_date: "2025-01-02"}
    expect:
      - {category: toys, order_count: 1, total_amount: 10.0}
      - {category: food, order_count: 1, total_amount: 4.5}
"""

STEPS = [
    {"deduplicate": {"keys": ["order_id", "category", "amount", "order_date"]}},
    {"filter": ["amount IS NOT NULL", "amount >= 0", "category IS NOT NULL"]},
    {"aggregate": {"by": ["category"], "measures": {
        "order_count": "count(*)", "total_amount": "round(sum(amount), 2)"}}},
]  # fmt: skip
NODE = {
    "description": "Clean orders, then one row per category",
    "inputs": {"orders": "source_data"},
    "outputs": ["gold.sales.by_category"],
}


class ScriptedModel:
    """Answers the configurator: first steps that fail the intent's example, then the right
    ones — shown the rows that came out, inside the same attempt."""

    def __init__(self):
        self.answers = [
            json.dumps({"steps": STEPS[2:]}),
            "```json\n" + json.dumps({"steps": STEPS}) + "\n```",
        ]
        self.prompts = []

    def complete(self, system, messages):
        self.prompts.append(messages[-1].content)
        return Completion(
            text=self.answers.pop(0),
            model="scripted",
            usage={"input_tokens": 10, "output_tokens": 5},
        )

    def list_models(self):
        return ["scripted"]


class FixedIntent:
    name, description, uses_model = "interpreter", "fixed", False

    def run(self, context):
        return Result(
            body={"ok": True, "files": {"intents/by_category.intent.yaml": INTENT}, "problems": []}
        )


class FixedDesign:
    name, description, uses_model = "architect", "fixed", False

    def run(self, context):
        return Result(
            body={
                "ok": True,
                "blueprint": {"pipelines": {"sales": {"nodes": {"by_category": NODE}}}},
            }
        )


def _apply_intent(root, goal, artifacts):
    path = Path(root) / "intents" / "by_category.intent.yaml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(INTENT)
    return {"written": [str(path)]}


@pytest.fixture
def project(tmp_path, monkeypatch):
    env = {**os.environ, "MLFLOW_DISABLE_AGENT_HINT": "1"}
    env.pop("DUCTA_CERTIFICATE_KEY", None)
    made = subprocess.run([sys.executable, "-m", "ducta", "init", "project", "--name", "shop"],
                          cwd=tmp_path, env=env, capture_output=True, text=True, timeout=300)  # fmt: skip
    assert made.returncode == 0, made.stdout + made.stderr
    root = tmp_path / "shop"
    config = root / "ducta.yaml"
    config.write_text(
        config.read_text().replace("  mode: local", "  engine: pandas\n  mode: local", 1)
    )
    monkeypatch.delenv("DUCTA_CERTIFICATE_KEY", raising=False)
    monkeypatch.setenv("MLFLOW_DISABLE_AGENT_HINT", "1")
    return root


def test_a_request_becomes_certified_results_without_code_from_a_model(project):
    model = ScriptedModel()
    specialists = {**SPECIALISTS, "interpreter": FixedIntent(), "architect": FixedDesign()}
    rt = Runtime(MemoryLedger(), provider_factory=lambda: model, specialists=specialists,
                 gate_actions={**GATE_ACTIONS, "apply_intent": _apply_intent})  # fmt: skip
    goal = rt.start("shop", "Orders and amount per category", ANA)

    assert rt.advance(goal.id, project)["goal"]["state"] == "intent_drafted"
    facts = [a for a in rt.ledger.artifacts(goal.id) if a.kind == "source_facts"][0].body
    assert "source_data" in facts["datasets"]
    rt.decide(goal.id, project, "intent_accepted", "approved", ANA)

    out = rt.advance(goal.id, project)
    assert out["goal"]["state"] == "reviewed", out
    configure = [t for t in rt.ledger.tasks(goal.id) if t.move == "configure"]
    assert [t.outcome for t in configure] == ["done"]
    assert "for category=toys: order_count should be 1 and is 3" in model.prompts[1]
    review = [a for a in rt.ledger.artifacts(goal.id) if a.kind == "review"][0].body
    assert review["cards"]["by_category"]["sentences"][0].startswith("Keep one row per")
    assert review["quality"]["by_category"]["checks"]["duplicates"]["columns"] == ["category"]

    rt.decide(goal.id, project, "design_approved", "approved", ANA)
    written = yaml.safe_load((project / "pipelines" / "sales.yaml").read_text())
    assert (
        "steps" in written["nodes"]["by_category"] and "run" not in written["nodes"]["by_category"]
    )

    out = rt.advance(goal.id, project)
    run_report = [a for a in rt.ledger.artifacts(goal.id) if a.kind == "run_report"]
    assert out["goal"]["state"] == "validated", run_report[0].body if run_report else out
    report = [a for a in rt.ledger.artifacts(goal.id) if a.kind == "validation_report"][0].body
    assert report["ok"] and all(c["passed"] for c in report["checks"])

    done = rt.decide(goal.id, project, "certified", "approved", ANA)
    assert done["goal"]["state"] == "done"
    assert done["action"]["certification"]["certified_by"]["username"] == "ana"
    usage = rt.ledger.get_goal(goal.id).usage
    assert usage.model_calls == 2 and usage.tokens == 30


def test_an_everyday_request_is_certified_with_no_model_at_all(tmp_path, monkeypatch):
    """The intent approved, the design, its steps and the run need no model call: the code
    derives them, and the dataset written holds the right rows."""
    from ducta_server.agents.evals import GOALS, run_goal
    from ducta_server.ai.evals import make_template

    monkeypatch.setenv("MLFLOW_DISABLE_AGENT_HINT", "1")

    class NoModel:
        def complete(self, system, messages):
            raise AssertionError(f"a model was asked: {messages[-1].content[:300]}")

    out = run_goal(make_template(tmp_path), GOALS[0], NoModel(), from_intent=True)
    assert out.passed, out
    assert out.model_calls == 0
