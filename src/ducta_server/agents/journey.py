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

The Horizon 1 journey as a state machine (ADR 0006 §3): which specialist may act in
which state, what it needs and produces, where a person must decide (gates), and where
a goal goes when a gate is rejected or a run fails. The Director chooses only among the
moves this allows; no model can pass a gate.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class Move:
    name: str
    specialist: str
    #: The states it may start from, and the state it leads to.
    starts: Tuple[str, ...]
    leads_to: str
    #: Artifact kinds it reads (the newest of each) and the one it writes.
    needs: Tuple[str, ...]
    produces: str
    #: The permission the person behind the goal must hold.
    permission: str
    #: Where an unsuccessful outcome leads (a failed run), when it is not a retry.
    on_failure: Optional[str] = None


@dataclass(frozen=True)
class Gate:
    name: str
    #: The state where the goal waits for a person, and where approval leads.
    waits_in: str
    leads_to: str
    #: Where a rejection sends the goal back (its note becomes the next attempt's feedback).
    rejected_to: str
    permission: str
    question: str
    #: What the runtime does on approval (applied by code, never by a model).
    action: Optional[str] = None


MOVES: Tuple[Move, ...] = (
    Move("explore", "explorer", ("new",), "explored", ("request",), "source_facts",
         "understand.run"),
    Move("interpret", "interpreter", ("explored",), "intent_drafted",
         ("request", "source_facts"), "intent", "ai.use"),
    Move("design", "architect", ("intent_accepted",), "designed",
         ("request", "intent", "source_facts"), "blueprint", "ai.use"),
    Move("configure", "stage_configurator", ("designed", "diagnosed"), "configured",
         ("intent", "blueprint", "source_facts"), "stage_plan", "ai.use"),
    Move("review", "reviewer", ("configured",), "reviewed", ("stage_plan", "intent"), "review",
         "pipeline.read"),
    Move("run", "runner", ("approved",), "ran", ("stage_plan",), "run_report",
         "pipeline.execute", on_failure="run_failed"),
    Move("diagnose", "sentinel", ("run_failed",), "diagnosed", ("run_report", "stage_plan"),
         "diagnosis", "ai.use"),
    Move("validate", "validator", ("ran",), "validated", ("run_report", "intent", "stage_plan"),
         "validation_report", "quality.read", on_failure="validation_failed"),
)  # fmt: skip

GATES: Tuple[Gate, ...] = (
    Gate("intent_accepted", "intent_drafted", "intent_accepted", "explored", "pipeline.write",
         "Is this the result you want?", action="apply_intent"),
    Gate("design_approved", "reviewed", "approved", "designed", "pipeline.write",
         "Do these steps build it the way you want?", action="apply_stage_plan"),
    Gate("certified", "validated", "done", "designed", "run.certify",
         "Do you certify these results?", action="certify_run"),
)  # fmt: skip

#: States in journey order, for timelines.
STATES = (
    "new", "explored", "intent_drafted", "intent_accepted", "designed", "configured",
    "reviewed", "approved", "ran", "run_failed", "diagnosed", "validated",
    "validation_failed", "done", "stopped",
)  # fmt: skip
FINAL = ("done", "stopped")


@dataclass
class Allowed:
    moves: List[Move] = field(default_factory=list)
    gate: Optional[Gate] = None

    @property
    def waiting_for_person(self) -> bool:
        return self.gate is not None


def allowed(state: str) -> Allowed:
    """What may happen next in *state*: moves for specialists, or a gate for a person."""
    gate = next((g for g in GATES if g.waits_in == state), None)
    if gate is not None:
        return Allowed(gate=gate)
    if state == "validation_failed":
        # The results do not hold: configure again with what failed as feedback.
        return Allowed(moves=[m for m in MOVES if m.name == "configure"])
    return Allowed(moves=[m for m in MOVES if state in m.starts])


def move(name: str) -> Move:
    found = next((m for m in MOVES if m.name == name), None)
    if found is None:
        raise KeyError(name)
    return found


def gate(name: str) -> Gate:
    found = next((g for g in GATES if g.name == name), None)
    if found is None:
        raise KeyError(name)
    return found


def describe() -> Dict[str, object]:
    """The journey as data, for the interface and the documentation."""
    return {
        "states": list(STATES),
        "moves": [
            {"name": m.name, "specialist": m.specialist, "from": list(m.starts), "to": m.leads_to,
             "needs": list(m.needs), "produces": m.produces, "permission": m.permission,
             "on_failure": m.on_failure}
            for m in MOVES
        ],
        "gates": [
            {"name": g.name, "waits_in": g.waits_in, "to": g.leads_to,
             "rejected_to": g.rejected_to, "permission": g.permission, "question": g.question}
            for g in GATES
        ],
    }  # fmt: skip
