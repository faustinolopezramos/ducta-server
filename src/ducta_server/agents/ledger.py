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

The task ledger (ADR 0006 §3): goals, the tasks the Director delegated, the artifacts
they produced, and the decisions people took at gates. Append-only: a task or a decision
is recorded once and never edited; a goal's state and usage are the only things that
change, and every change is a recorded event.

:class:`Ledger` is what the runtime writes to. :class:`MemoryLedger` keeps it in memory
(tests, the CLI); the server keeps it in its database
(:class:`ducta_server.server.db.stores.agent_store.DatabaseLedger`).
"""

from __future__ import annotations

import copy
import hashlib
import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Protocol


def now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def new_id() -> str:
    return uuid.uuid4().hex


def digest(body: Any) -> str:
    """The content hash of an artifact body (canonical JSON)."""
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, default=str, separators=(",", ":")).encode()
    ).hexdigest()


@dataclass
class Budget:
    """The most a goal may spend before it stops and says why."""

    max_tasks: int = 30
    max_attempts_per_task: int = 3
    max_model_calls: int = 60
    max_tokens: int = 400_000
    max_seconds: int = 3600

    @classmethod
    def of(cls, data: Optional[Dict[str, Any]]) -> "Budget":
        known = {k: int(v) for k, v in (data or {}).items() if k in cls.__dataclass_fields__}
        return cls(**known)


@dataclass
class Usage:
    tasks: int = 0
    model_calls: int = 0
    tokens: int = 0
    seconds: float = 0.0

    def over(self, budget: Budget) -> Optional[str]:
        """Why this usage is over *budget*, or ``None``."""
        if self.tasks >= budget.max_tasks:
            return f"the goal ran {self.tasks} tasks (budget {budget.max_tasks})"
        if self.model_calls >= budget.max_model_calls:
            return f"the goal made {self.model_calls} model calls (budget {budget.max_model_calls})"
        if self.tokens >= budget.max_tokens:
            return f"the goal used {self.tokens:,} tokens (budget {budget.max_tokens:,})"
        if self.seconds >= budget.max_seconds:
            return f"the goal took {self.seconds:.0f} s (budget {budget.max_seconds} s)"
        return None


@dataclass
class Goal:
    id: str
    project_id: str
    request: str
    env: str
    person: Dict[str, Any]
    state: str = "new"
    budget: Budget = field(default_factory=Budget)
    usage: Usage = field(default_factory=Usage)
    #: Why the goal stopped or waits, said for a person.
    note: str = ""
    created_at: str = field(default_factory=now)
    updated_at: str = field(default_factory=now)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Artifact:
    id: str
    goal_id: str
    kind: str
    body: Dict[str, Any]
    sha: str
    task_id: Optional[str] = None
    created_at: str = field(default_factory=now)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Task:
    """One delegation: a specialist's attempt at a move, with both audits."""

    id: str
    goal_id: str
    move: str
    specialist: str
    attempt: int
    state_before: str
    #: ``{kind: {"id", "sha"}}`` of the artifacts it read.
    inputs: Dict[str, Dict[str, str]] = field(default_factory=dict)
    output: Optional[Dict[str, str]] = None
    #: ``done`` | ``rejected_by_code`` | ``rejected_by_director`` | ``failed`` |
    #: ``needs_person`` | ``unsuccessful``
    outcome: str = "running"
    code_audit: Dict[str, Any] = field(default_factory=dict)
    director_review: Dict[str, Any] = field(default_factory=dict)
    feedback: List[str] = field(default_factory=list)
    provider: Optional[str] = None
    model: Optional[str] = None
    model_calls: int = 0
    tokens: int = 0
    error: str = ""
    started_at: str = field(default_factory=now)
    finished_at: Optional[str] = None
    duration_ms: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class GateDecision:
    id: str
    goal_id: str
    gate: str
    decision: str  # approved | rejected
    person: Dict[str, Any]
    note: str = ""
    created_at: str = field(default_factory=now)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class Ledger(Protocol):
    def add_goal(self, goal: Goal) -> None: ...

    def get_goal(self, goal_id: str) -> Goal: ...

    def save_goal(self, goal: Goal) -> None: ...

    def add_artifact(self, artifact: Artifact) -> None: ...

    def artifacts(self, goal_id: str) -> List[Artifact]: ...

    def add_task(self, task: Task) -> None: ...

    def finish_task(self, task: Task) -> None: ...

    def tasks(self, goal_id: str) -> List[Task]: ...

    def add_decision(self, decision: GateDecision) -> None: ...

    def decisions(self, goal_id: str) -> List[GateDecision]: ...


class MemoryLedger:
    """A ledger in memory (tests, the CLI)."""

    def __init__(self) -> None:
        self._goals: Dict[str, Goal] = {}
        self._artifacts: List[Artifact] = []
        self._tasks: Dict[str, Task] = {}
        self._order: List[str] = []
        self._decisions: List[GateDecision] = []

    def add_goal(self, goal: Goal) -> None:
        self._goals[goal.id] = copy.deepcopy(goal)

    def get_goal(self, goal_id: str) -> Goal:
        if goal_id not in self._goals:
            raise KeyError(goal_id)
        return copy.deepcopy(self._goals[goal_id])

    def save_goal(self, goal: Goal) -> None:
        goal.updated_at = now()
        self._goals[goal.id] = copy.deepcopy(goal)

    def add_artifact(self, artifact: Artifact) -> None:
        self._artifacts.append(copy.deepcopy(artifact))

    def artifacts(self, goal_id: str) -> List[Artifact]:
        return [copy.deepcopy(a) for a in self._artifacts if a.goal_id == goal_id]

    def add_task(self, task: Task) -> None:
        if task.id in self._tasks:
            raise ValueError(f"task {task.id} is recorded already")
        self._tasks[task.id] = copy.deepcopy(task)
        self._order.append(task.id)

    def finish_task(self, task: Task) -> None:
        current = self._tasks.get(task.id)
        if current is None or current.outcome != "running":
            raise ValueError(f"task {task.id} is not running: a finished task is never changed")
        self._tasks[task.id] = copy.deepcopy(task)

    def tasks(self, goal_id: str) -> List[Task]:
        return [
            copy.deepcopy(self._tasks[i]) for i in self._order if self._tasks[i].goal_id == goal_id
        ]

    def add_decision(self, decision: GateDecision) -> None:
        self._decisions.append(copy.deepcopy(decision))

    def decisions(self, goal_id: str) -> List[GateDecision]:
        return [copy.deepcopy(d) for d in self._decisions if d.goal_id == goal_id]


def latest(artifacts: List[Artifact], kind: str) -> Optional[Artifact]:
    found = [a for a in artifacts if a.kind == kind]
    return found[-1] if found else None
