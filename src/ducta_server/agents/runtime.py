"""
Copyright (C) 2024-2026 Faustino Lopez Ramos

This file is part of ducta_server.

Licensed under the Apache License, Version 2.0 (the "License"); you may not
use this file except in compliance with the License. You may obtain a copy
of the License at

    https://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
License for the specific language governing permissions and limitations
under the License.

SPDX-License-Identifier: Apache-2.0

The runtime under the Director: code, not a model. It enforces

* **allowed moves** — the journey's state machine (:mod:`ducta_server.agents.journey`);
* **permissions** — every task runs with the permissions of the person behind the goal;
* **the audit by code** — every result checked (:mod:`ducta_server.agents.audits`) before
  the Director reviews it; failures go back with their reasons, up to a retry limit;
* **gates** — the goal stops and waits for a person; only :meth:`Runtime.decide`, called
  for a person, passes one, and the gate's action is code;
* **budgets** — tasks, attempts, model calls, tokens and time per goal;
* **the ledger** — every task, artifact and decision recorded, append-only.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ducta_server.agents import action_log, audits, journey
from ducta_server.agents.base import Context, MeteredProvider
from ducta_server.agents.director import Director
from ducta_server.agents.ledger import (
    Artifact,
    Budget,
    GateDecision,
    Goal,
    Ledger,
    Task,
    digest,
    latest,
    new_id,
    now,
)
from ducta_server.agents.specialists import SPECIALISTS

#: The name the Director's actions are logged under (:mod:`ducta_server.agents.action_log`).
AGENT = "director"


class AgentError(Exception):
    """A request the runtime refuses; ``status`` is the HTTP status it maps to."""

    status = 400

    def __init__(self, message: str, *, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.message = message
        if status is not None:
            self.status = status


def can(person: Dict[str, Any], permission: str) -> bool:
    perms = set(person.get("permissions") or [])
    return "*" in perms or permission in perms


# ── gate actions: code, run after a person approved ──────────────────────────


def apply_intent(root: Path, goal: Goal, artifacts: List[Artifact]) -> Dict[str, Any]:
    from ducta_server.ai.apply import apply_draft
    from ducta_server.ai.drafts import load_draft

    intent = latest(artifacts, "intent")
    if intent is None:
        raise AgentError("There is no intent to apply.", status=409)
    written = apply_draft(root, load_draft(root, intent.body["draft_id"]))
    return {"written": written}


def apply_stage_plan(root: Path, goal: Goal, artifacts: List[Artifact]) -> Dict[str, Any]:
    from ducta_server.agents.engine_access import apply_plan

    plan, review = latest(artifacts, "stage_plan"), latest(artifacts, "review")
    if plan is None:
        raise AgentError("There is no stage plan to apply.", status=409)
    return {
        "written": apply_plan(root, plan.body, (review.body if review else {}).get("quality") or {})
    }


def certify_run(root: Path, goal: Goal, artifacts: List[Artifact]) -> Dict[str, Any]:
    from ducta_server.agents.certify import certify

    report = latest(artifacts, "validation_report")
    if report is None or not report.body.get("ok"):
        raise AgentError("Only results that passed validation are certified.", status=409)
    return certify(root, goal.env, (report.body.get("certificate") or {}).get("run_id"), goal.person,
                   checks=report.body.get("checks") or [])  # fmt: skip


GATE_ACTIONS: Dict[str, Callable[[Path, Goal, List[Artifact]], Dict[str, Any]]] = {
    "apply_intent": apply_intent,
    "apply_stage_plan": apply_stage_plan,
    "certify_run": certify_run,
}


class Runtime:
    def __init__(
        self,
        ledger: Ledger,
        *,
        provider_factory: Optional[Callable[[], Any]] = None,
        provider_for: Optional[Callable[[str, Path], Any]] = None,
        specialists: Optional[Dict[str, Any]] = None,
        gate_actions: Optional[Dict[str, Callable[..., Dict[str, Any]]]] = None,
    ) -> None:
        self.ledger = ledger
        self.provider_factory = provider_factory
        #: ``(move, project root) -> provider``: the model of one step, when steps have
        #: their own (``[steps.*]`` in ``ai.toml``). Without it, one model does them all.
        self.provider_for = provider_for
        self.specialists = specialists if specialists is not None else SPECIALISTS
        self.gate_actions = gate_actions if gate_actions is not None else GATE_ACTIONS

    # ── goals ────────────────────────────────────────────────────────────

    def start(
        self,
        project_id: str,
        request: str,
        person: Dict[str, Any],
        *,
        env: str = "dev",
        budget: Optional[Dict[str, Any]] = None,
    ) -> Goal:
        if not request or not request.strip():
            raise AgentError("Say what result you want.")
        if not can(person, "ai.use"):
            raise AgentError("Starting a goal takes the ai.use permission.", status=403)
        goal = Goal(id=new_id(), project_id=project_id, request=request.strip(), env=env,
                    person=_person(person), budget=Budget.of(budget))  # fmt: skip
        self.ledger.add_goal(goal)
        self.ledger.add_artifact(
            Artifact(
                new_id(),
                goal.id,
                "request",
                {"request": goal.request},
                digest({"request": goal.request}),
            )
        )
        return goal

    def status(self, goal_id: str) -> Dict[str, Any]:
        goal = self.ledger.get_goal(goal_id)
        allowed = journey.allowed(goal.state)
        return {
            "goal": goal.to_dict(),
            "waiting_for": (
                {
                    "gate": allowed.gate.name,
                    "question": allowed.gate.question,
                    "permission": allowed.gate.permission,
                }
                if allowed.gate
                else None
            ),  # fmt: skip
            "next_moves": [m.name for m in allowed.moves],
            "tasks": [t.to_dict() for t in self.ledger.tasks(goal_id)],
            "artifacts": [a.to_dict() for a in self.ledger.artifacts(goal_id)],
            "decisions": [d.to_dict() for d in self.ledger.decisions(goal_id)],
        }

    def stop(self, goal_id: str, person: Dict[str, Any], note: str = "") -> Goal:
        goal = self.ledger.get_goal(goal_id)
        goal.state, goal.note = (
            "stopped",
            note or f"stopped by {person.get('username', 'a person')}",
        )
        self.ledger.save_goal(goal)
        return goal

    # ── tasks ────────────────────────────────────────────────────────────

    def _feedback(self, goal_id: str, move: journey.Move) -> List[str]:
        """Rejection notes that sent the goal back to where *move* starts."""
        out = []
        for d in self.ledger.decisions(goal_id):
            g = journey.gate(d.gate)
            if d.decision == "rejected" and g.rejected_to in move.starts and d.note:
                out.append(f"{d.person.get('username', 'A person')} said: {d.note}")
        return out

    def step(
        self, goal_id: str, project_root: Path, director: Optional[Director] = None
    ) -> Dict[str, Any]:
        """Run the next move of the goal (with its retries). Returns what happened."""
        goal = self.ledger.get_goal(goal_id)
        director = director or Director()
        if goal.state in journey.FINAL:
            return {"status": goal.state}
        allowed = journey.allowed(goal.state)
        if allowed.waiting_for_person:
            return {"status": "waiting", "gate": allowed.gate.name}  # type: ignore[union-attr]
        if not allowed.moves:
            return {"status": "stuck", "state": goal.state}
        reason = goal.usage.over(goal.budget)
        if reason:
            goal.state, goal.note = "stopped", f"Budget spent: {reason}."
            self.ledger.save_goal(goal)
            return {"status": "stopped", "reason": goal.note}
        move = director.choose(goal, allowed.moves)
        if move.name not in {m.name for m in allowed.moves}:  # a Director cannot pick outside them
            raise AgentError(f"'{move.name}' is not allowed in state '{goal.state}'.", status=409)
        if not can(goal.person, move.permission):
            goal.note = (
                f"The next step ({move.label or move.name}) takes the {move.permission} permission."
            )
            self.ledger.save_goal(goal)
            return {"status": "forbidden", "reason": goal.note}
        specialist = self.specialists[move.specialist]
        artifacts = self.ledger.artifacts(goal_id)
        inputs = {k: a for k in move.needs if (a := latest(artifacts, k)) is not None}
        if (
            move.name == "configure"
            and latest(artifacts, "diagnosis") is not None
            and goal.state == "diagnosed"
        ):
            inputs["diagnosis"] = latest(artifacts, "diagnosis")  # type: ignore[assignment]
        if move.name == "configure" and (before := latest(artifacts, "stage_plan")) is not None:
            # Sent back by a person or by the results: the steps to change, not to start over.
            inputs["stage_plan"] = before
        feedback = self._feedback(goal_id, move)
        if goal.state == "validation_failed":
            report = latest(artifacts, "validation_report")
            feedback += [f"validation failed: {c['check']} ({c.get('detail', '')})"
                         for c in ((report.body.get("checks") or []) if report else []) if not c.get("passed")]  # fmt: skip

        # What every attempt is told: the people's notes (and what validation found).
        # The problems of an attempt go to the next one only: a model told about
        # mistakes it has already fixed tends to undo the fix.
        base = list(feedback)
        for attempt in range(1, goal.budget.max_attempts_per_task + 1):
            goal = self.ledger.get_goal(goal_id)
            task = Task(id=new_id(), goal_id=goal_id, move=move.name, specialist=move.specialist,
                        attempt=attempt, state_before=goal.state,
                        inputs={k: {"id": a.id, "sha": a.sha} for k, a in inputs.items()},
                        feedback=list(feedback))  # fmt: skip
            self.ledger.add_task(task)
            provider = None
            started = time.monotonic()
            try:
                if getattr(specialist, "uses_model", False):
                    raw = self._model_of(move.name, Path(project_root))
                    if raw is not None:
                        provider = MeteredProvider(
                            raw, calls_left=goal.budget.max_model_calls - goal.usage.model_calls,
                            tokens_left=goal.budget.max_tokens - goal.usage.tokens,
                        )  # fmt: skip
                ctx = Context(project_root=Path(project_root), env=goal.env, goal_id=goal_id,
                              request=goal.request, inputs=inputs, feedback=list(feedback),
                              provider=provider, person=goal.person, attempt=attempt,
                              attempts=goal.budget.max_attempts_per_task)  # fmt: skip
                result = specialist.run(ctx)
            except Exception as e:  # noqa: BLE001 — recorded on the task; the goal waits
                self._finish(
                    goal,
                    task,
                    provider,
                    started,
                    outcome="failed",
                    error=f"{type(e).__name__}: {e}",
                )
                goal = self.ledger.get_goal(goal_id)
                goal.note = f"{move.label or move.name} failed: {str(e)[:400]}"
                self.ledger.save_goal(goal)
                return {"status": "failed", "task": task.id, "error": goal.note}
            if result.questions:
                self._finish(goal, task, provider, started, outcome="needs_person")
                goal = self.ledger.get_goal(goal_id)
                goal.note = "Questions for you: " + " | ".join(result.questions)
                self.ledger.save_goal(goal)
                return {"status": "needs_person", "questions": result.questions}
            body = result.body or {}
            problems = audits.audit(move.produces, Path(project_root), goal.env, body,
                                    {k: a.body for k, a in inputs.items()})  # fmt: skip
            task.code_audit = {"ok": not problems, "problems": problems}
            if problems:
                self._finish(goal, task, provider, started, outcome="rejected_by_code")
                feedback = base + problems
                continue
            # The Director judges what a model wrote. A specialist without one returns
            # facts its code found: asking again gives the same facts, so a rejection
            # could only spend the attempts and leave the goal stuck.
            concerns: List[str] = []
            if getattr(specialist, "uses_model", False) and not result.by_code:
                # What code corrected is for the person: a model reads it as faults left.
                seen = {k: v for k, v in body.items() if k != "corrections"}
                review = director.review(goal, move, seen)
                task.director_review = review
                if not review.get("ok", True):
                    reasons = list(review.get("reasons") or [])
                    if attempt < goal.budget.max_attempts_per_task:
                        self._finish(goal, task, provider, started, outcome="rejected_by_director")
                        feedback = base + reasons
                        continue
                    # The review is advisory (code has passed the result): on the last
                    # attempt the goal goes on, the concerns stay in view, and a person
                    # decides at the next gate.
                    concerns = _unique(reasons)
            artifact = Artifact(
                new_id(), goal_id, move.produces, body, digest(body), task_id=task.id
            )
            self.ledger.add_artifact(artifact)
            task.output = {"id": artifact.id, "kind": artifact.kind, "sha": artifact.sha}
            outcome = "unsuccessful" if result.unsuccessful else "done"
            self._finish(goal, task, provider, started, outcome=outcome)
            goal = self.ledger.get_goal(goal_id)
            goal.state = (
                move.on_failure if (result.unsuccessful and move.on_failure) else move.leads_to
            )
            goal.note = result.summary
            if concerns:
                goal.note = (f"{result.summary} " if result.summary else "") + (
                    "The Director still had concerns: " + " ".join(concerns)
                )
            self.ledger.save_goal(goal)
            return {"status": outcome, "task": task.id, "state": goal.state}

        goal = self.ledger.get_goal(goal_id)
        tries = goal.budget.max_attempts_per_task
        goal.note = f"{move.label or move.name} was sent back {tries} times. " + " ".join(
            _unique(feedback)[-3:]
        )
        self.ledger.save_goal(goal)
        return {"status": "needs_person", "reason": goal.note}

    def _model_of(self, move: str, project_root: Path) -> Any:
        if self.provider_for is not None:
            return self.provider_for(move, project_root)
        return self.provider_factory() if self.provider_factory else None

    def _finish(self, goal: Goal, task: Task, provider: Optional[MeteredProvider], started: float,
                *, outcome: str, error: str = "") -> None:  # fmt: skip
        task.outcome, task.error = outcome, error
        task.finished_at = now()
        task.duration_ms = int((time.monotonic() - started) * 1000)
        if provider is not None:
            task.provider, task.model = provider.name, provider.model
            task.model_calls, task.tokens = provider.calls, provider.tokens
        self.ledger.finish_task(task)
        goal = self.ledger.get_goal(goal.id)
        goal.usage.tasks += 1
        goal.usage.model_calls += task.model_calls
        goal.usage.tokens += task.tokens
        goal.usage.seconds += task.duration_ms / 1000
        self.ledger.save_goal(goal)

    def advance(self, goal_id: str, project_root: Path, director: Optional[Director] = None,
                max_moves: int = 20) -> Dict[str, Any]:  # fmt: skip
        """Run moves until the goal waits for a person, stops, or finishes."""
        last: Dict[str, Any] = {}
        for _ in range(max_moves):
            last = self.step(goal_id, project_root, director)
            if last.get("status") not in ("done", "unsuccessful"):
                break
        return {**last, "goal": self.ledger.get_goal(goal_id).to_dict()}

    # ── gates: only a person passes one ─────────────────────────────────

    def decide(self, goal_id: str, project_root: Path, gate_name: str, decision: str,
               person: Dict[str, Any], note: str = "") -> Dict[str, Any]:  # fmt: skip
        goal = self.ledger.get_goal(goal_id)
        try:
            gate = journey.gate(gate_name)
        except KeyError as e:
            raise AgentError(f"There is no gate '{gate_name}'.", status=404) from e
        if goal.state != gate.waits_in:
            raise AgentError(
                f"The goal is not waiting at '{gate_name}' (it is {goal.state}).", status=409
            )
        if decision not in ("approved", "rejected"):
            raise AgentError("Decide 'approved' or 'rejected'.")
        if not can(person, gate.permission):
            raise AgentError(
                f"Deciding '{gate_name}' takes the {gate.permission} permission.", status=403
            )
        if decision == "rejected" and not note.strip():
            raise AgentError("Say what to change: the note goes to the next attempt.")
        outcome: Dict[str, Any] = {}
        if decision == "approved" and gate.action:
            outcome = self.gate_actions[gate.action](
                Path(project_root), goal, self.ledger.artifacts(goal_id)
            )
        self.ledger.add_decision(
            GateDecision(new_id(), goal_id, gate.name, decision, _person(person), note.strip())
        )
        # The same history every agent writes (Sentinel's and Architect's actions):
        # what a person let an agent do, or sent back, in one place per project.
        action_log.record(
            Path(project_root),
            AGENT,
            f"gate.{gate.name}",
            target={"goal": goal_id, "request": goal.request},
            result=decision,
            reason=note.strip(),
            actor=str(person.get("username") or person.get("id") or "") or None,
            action_result=outcome or None,
        )
        goal = self.ledger.get_goal(goal_id)
        goal.state = gate.leads_to if decision == "approved" else gate.rejected_to
        goal.note = gate_note(gate, decision, note)
        self.ledger.save_goal(goal)
        return {"goal": goal.to_dict(), "action": outcome}


def _person(person: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": person.get("id"), "username": person.get("username"),
            "permissions": sorted(person.get("permissions") or [])}  # fmt: skip


def _unique(reasons: List[str]) -> List[str]:
    """Each reason once, in order, ending with a full stop: a model often repeats itself."""
    seen: List[str] = []
    for r in reasons:
        text = str(r).strip()
        if text and not text.endswith((".", "?", "!")):
            text += "."
        if text and text not in seen:
            seen.append(text)
    return seen


def gate_note(gate: Any, decision: str, note: str = "") -> str:
    """A person's decision at *gate*, said the way the goal's page shows it."""
    subject = getattr(gate, "subject", "") or gate.name
    if decision == "approved":
        text = f"{subject} was approved."
    else:
        text = f"{subject} was sent back."
    note = note.strip()
    return f"{text} Note: {note}" if note else text
