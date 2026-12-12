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
    #: What this step is for, in the person's words: the Director judges the step's
    #: result against it, not against the finished goal, which later steps build.
    purpose: str = ""
    #: The step as the person reads it in a note ("Reading the sources").
    label: str = ""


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
    #: What the person decides on, as a note names it ("The design was approved.").
    subject: str = ""


MOVES: Tuple[Move, ...] = (
    Move("explore", "explorer", ("new",), "explored", ("request",), "source_facts",
         "understand.run",
         purpose="read the project's sources: their tables, columns and row counts. It builds "
                 "nothing yet; later steps use these facts to write and build the result.",
         label="Reading the sources"),
    Move("interpret", "interpreter", ("explored",), "intent_drafted",
         ("request", "source_facts"), "intent", "ai.use",
         purpose="write the result wanted as an intent: its grain, columns, rules and examples, "
                 "from the sources read. Nothing is built or run yet.",
         label="Writing the result wanted"),
    Move("design", "architect", ("intent_accepted",), "designed",
         ("request", "intent", "source_facts"), "blueprint", "ai.use",
         purpose="design the datasets and pipelines that produce the accepted intent from the "
                 "sources. The steps are configured and run later.",
         label="Designing the pipelines"),
    Move("configure", "stage_configurator", ("designed", "diagnosed"), "configured",
         ("intent", "blueprint", "source_facts"), "stage_plan", "ai.use",
         purpose="configure each step of the designed pipelines so that, once run, they "
                 "produce the intent. Nothing has run yet.",
         label="Configuring the steps"),
    Move("review", "reviewer", ("configured",), "reviewed", ("stage_plan", "intent"), "review",
         "pipeline.read",
         purpose="summarise each configured step for the person who approves the design.",
         label="Reviewing the steps"),
    Move("run", "runner", ("approved",), "ran", ("stage_plan",), "run_report",
         "pipeline.execute", on_failure="run_failed",
         purpose="run the approved pipelines.", label="Running the pipelines"),
    Move("diagnose", "sentinel", ("run_failed",), "diagnosed", ("run_report", "stage_plan"),
         "diagnosis", "ai.use",
         purpose="say why the run failed, so the steps can be configured again.",
         label="Diagnosing the failed run"),
    Move("validate", "validator", ("ran",), "validated", ("run_report", "intent", "stage_plan"),
         "validation_report", "quality.read", on_failure="validation_failed",
         purpose="check the results of the run against the intent.",
         label="Checking the results"),
)  # fmt: skip

GATES: Tuple[Gate, ...] = (
    Gate("intent_accepted", "intent_drafted", "intent_accepted", "explored", "pipeline.write",
         "Is this the result you want?", action="apply_intent", subject="The result wanted"),
    Gate("design_approved", "reviewed", "approved", "designed", "pipeline.write",
         "Do these steps build it the way you want?", action="apply_stage_plan",
         subject="The design"),
    Gate("certified", "validated", "done", "designed", "run.certify",
         "Do you certify these results?", action="certify_run", subject="The results"),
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
             "on_failure": m.on_failure, "purpose": m.purpose, "label": m.label}
            for m in MOVES
        ],
        "gates": [
            {"name": g.name, "waits_in": g.waits_in, "to": g.leads_to,
             "rejected_to": g.rejected_to, "permission": g.permission, "question": g.question}
            for g in GATES
        ],
    }  # fmt: skip
