"""The runtime under the Director (ADR 0006 §3): code enforces moves, gates, permissions,
the audit by code, budgets and an append-only ledger."""

from __future__ import annotations

from pathlib import Path

import pytest

from ducta_server.agents import journey
from ducta_server.agents.base import Result
from ducta_server.agents.director import Director
from ducta_server.agents.ledger import MemoryLedger
from ducta_server.agents.runtime import AgentError, Runtime

ALL = {"id": "u1", "username": "ana", "permissions": ["*"]}
VIEWER = {"id": "u2", "username": "vic", "permissions": ["ai.use", "understand.run"]}


class Fake:
    uses_model = False

    def __init__(self, name, bodies):
        self.name, self.description, self.bodies, self.seen = name, name, list(bodies), []

    def run(self, context):
        self.seen.append(list(context.feedback))
        body = self.bodies.pop(0) if len(self.bodies) > 1 else self.bodies[0]
        return body if isinstance(body, Result) else Result(body=body, summary=self.name)


def _specialists(**over):
    base = {
        "explorer": Fake("explorer", [{"datasets": {"sources.x": {"columns": []}}}]),
        "interpreter": Fake("interpreter", [{"ok": True, "files": {"intents/a.intent.yaml": "x"}}]),
        "architect": Fake("architect", [{"ok": True, "blueprint": {"pipelines": {"p": {}}}}]),
        "stage_configurator": Fake("stage_configurator", [{"invalid": "not JSON"}]),
        "reviewer": Fake("reviewer", [{"cards": {"n": {}}}]),
        "runner": Fake("runner", [{"ok": True}]),
        "sentinel": Fake("sentinel", [{"failures": []}]),
        "validator": Fake("validator", [{"ok": True, "checks": []}]),
    }
    base.update(over)
    return base


def _runtime(**over):
    noop = {
        name: (lambda root, goal, artifacts: {})
        for name in ("apply_intent", "apply_stage_plan", "certify_run")
    }
    return Runtime(MemoryLedger(), specialists=_specialists(**over), gate_actions=noop)


def test_the_goal_stops_at_each_gate_and_only_a_person_passes_it(tmp_path):
    rt = _runtime()
    goal = rt.start("p1", "daily sales", ALL)
    out = rt.advance(goal.id, tmp_path)
    assert out["status"] == "waiting" and out["goal"]["state"] == "intent_drafted"
    assert rt.step(goal.id, tmp_path)["status"] == "waiting"  # no model, no runtime, passes it
    rt.decide(goal.id, tmp_path, "intent_accepted", "approved", ALL)
    assert rt.ledger.get_goal(goal.id).state == "intent_accepted"


def test_the_audit_by_code_sends_bad_results_back_with_their_reasons(tmp_path):
    configurator = Fake("stage_configurator", [{"invalid": "not JSON"}])
    rt = _runtime(stage_configurator=configurator)
    goal = rt.start("p1", "daily sales", ALL)
    rt.advance(goal.id, tmp_path)
    rt.decide(goal.id, tmp_path, "intent_accepted", "approved", ALL)
    out = rt.advance(goal.id, tmp_path)
    assert (
        out["status"] == "needs_person"
        and "did not pass its checks after 3 attempts" in out["reason"]
    )
    outcomes = [t.outcome for t in rt.ledger.tasks(goal.id) if t.move == "configure"]
    assert outcomes == ["rejected_by_code"] * 3
    assert configurator.seen[1] == ["not JSON"]  # the second attempt is told why


def test_a_rejected_gate_goes_back_with_the_persons_note(tmp_path):
    interpreter = Fake("interpreter", [{"ok": True, "files": {"intents/a.intent.yaml": "x"}}])
    rt = _runtime(interpreter=interpreter)
    goal = rt.start("p1", "daily sales", ALL)
    rt.advance(goal.id, tmp_path)
    with pytest.raises(AgentError, match="Say what to change"):
        rt.decide(goal.id, tmp_path, "intent_accepted", "rejected", ALL)
    rt.decide(goal.id, tmp_path, "intent_accepted", "rejected", ALL, note="per store, not per city")
    assert rt.ledger.get_goal(goal.id).state == "explored"
    rt.advance(goal.id, tmp_path)
    assert interpreter.seen[-1] == ["ana said: per store, not per city"]


def test_gates_and_moves_take_the_persons_permissions(tmp_path):
    rt = _runtime()
    goal = rt.start("p1", "daily sales", VIEWER)
    rt.advance(goal.id, tmp_path)
    with pytest.raises(AgentError) as e:
        rt.decide(goal.id, tmp_path, "intent_accepted", "approved", VIEWER)
    assert e.value.status == 403
    with pytest.raises(AgentError, match="ai.use"):
        rt.start("p1", "x", {"permissions": ["pipeline.read"]})


def test_a_gate_cannot_be_passed_out_of_turn(tmp_path):
    rt = _runtime()
    goal = rt.start("p1", "daily sales", ALL)
    with pytest.raises(AgentError) as e:
        rt.decide(goal.id, tmp_path, "certified", "approved", ALL)
    assert e.value.status == 409


def test_a_failed_run_is_diagnosed_and_configured_again(tmp_path):
    runner = Fake("runner", [Result(body={"ok": False, "pipelines": {}}, unsuccessful=True)])
    plan = {
        "pipelines": {
            "p": {"nodes": {"n": {"inputs": {"a": "sources.x"}, "outputs": ["o"], "steps": []}}}
        }
    }
    rt = _runtime(runner=runner, stage_configurator=Fake("stage_configurator", [plan]))
    rt.specialists["explorer"] = Fake(
        "explorer", [{"datasets": {"sources.x": {"columns": [{"name": "a"}]}}}]
    )
    goal = rt.start("p1", "daily sales", ALL)
    rt.advance(goal.id, tmp_path)
    rt.decide(goal.id, tmp_path, "intent_accepted", "approved", ALL)
    rt.advance(goal.id, tmp_path)
    rt.decide(goal.id, tmp_path, "design_approved", "approved", ALL)
    out = rt.step(goal.id, tmp_path)
    assert out["status"] == "unsuccessful" and out["state"] == "run_failed"
    assert rt.step(goal.id, tmp_path)["state"] == "diagnosed"
    assert journey.allowed("diagnosed").moves[0].name == "configure"


def test_the_budget_stops_the_goal_and_says_why(tmp_path):
    rt = _runtime()
    goal = rt.start("p1", "daily sales", ALL, budget={"max_tasks": 1})
    rt.step(goal.id, tmp_path)
    out = rt.step(goal.id, tmp_path)
    assert out["status"] == "stopped" and "Budget spent" in out["reason"]


def test_the_director_reviews_and_can_send_back(tmp_path):
    class Picky(Director):
        def __init__(self):
            super().__init__()
            self.calls = 0

        def review(self, goal, move, body):
            self.calls += 1
            return {"ok": self.calls > 1, "reasons": ["say which datasets"], "by": "model"}

    explorer = Fake("explorer", [{"datasets": {"sources.x": {}}}])
    rt = _runtime(explorer=explorer)
    goal = rt.start("p1", "daily sales", ALL)
    rt.step(goal.id, tmp_path, Picky())
    tasks = rt.ledger.tasks(goal.id)
    assert [t.outcome for t in tasks] == ["rejected_by_director", "done"]
    assert explorer.seen[1] == ["say which datasets"]


def test_the_ledger_never_changes_a_finished_task(tmp_path):
    rt = _runtime()
    goal = rt.start("p1", "daily sales", ALL)
    rt.step(goal.id, tmp_path)
    (task,) = rt.ledger.tasks(goal.id)
    with pytest.raises(ValueError, match="never changed"):
        rt.ledger.finish_task(task)


def test_specialists_never_call_each_other_or_the_runtime():
    source = (
        Path(__file__).resolve().parents[2] / "src/ducta_server/agents/specialists.py"
    ).read_text()
    assert "SPECIALISTS[" not in source.split("SPECIALISTS: Dict")[0]
    assert "from ducta_server.agents.runtime" not in source and "Runtime(" not in source
