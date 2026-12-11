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

The task ledger in the server's database (ADR 0006 §3). :class:`AgentStore` is async,
like every store; :class:`DatabaseLedger` gives the runtime — which runs in a worker
thread — the synchronous :class:`ducta_server.agents.ledger.Ledger` it writes to, by handing
each call to the server's event loop.

Tasks, artifacts and decisions are inserted with a sequence number and never changed,
except a task's one finishing write; goals change state and usage only.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict
from typing import Any, Dict, List, Type

from sqlalchemy import func, select

from ducta_server.agents.ledger import Artifact, Budget, GateDecision, Goal, Task, Usage
from ducta_server.server.db.models import (
    AgentArtifactRow,
    AgentDecisionRow,
    AgentGoalRow,
    AgentTaskRow,
)
from ducta_server.server.db.stores.understand_store import _factory


def _goal(row: AgentGoalRow) -> Goal:
    data = json.loads(row.data)
    data["budget"] = Budget(**data.get("budget", {}))
    data["usage"] = Usage(**data.get("usage", {}))
    return Goal(**data)


class AgentStore:
    async def add_goal(self, goal: Goal) -> None:
        async with _factory()() as session:
            session.add(AgentGoalRow(id=goal.id, project_id=goal.project_id,
                                     user_id=goal.person.get("id"), state=goal.state,
                                     data=json.dumps(goal.to_dict(), default=str)))  # fmt: skip
            await session.commit()

    async def get_goal(self, goal_id: str) -> Goal:
        async with _factory()() as session:
            row = await session.get(AgentGoalRow, goal_id)
            if row is None:
                raise KeyError(goal_id)
            return _goal(row)

    async def save_goal(self, goal: Goal) -> None:
        async with _factory()() as session:
            row = await session.get(AgentGoalRow, goal.id)
            if row is None:
                raise KeyError(goal.id)
            row.state = goal.state
            row.data = json.dumps(goal.to_dict(), default=str)
            await session.commit()

    async def goals(self, project_id: str, limit: int = 50) -> List[Goal]:
        async with _factory()() as session:
            rows = (
                await session.execute(
                    select(AgentGoalRow).where(AgentGoalRow.project_id == project_id)
                    .order_by(AgentGoalRow.updated_at.desc()).limit(limit)
                )
            ).scalars()  # fmt: skip
            return [_goal(r) for r in rows]

    async def _insert(
        self, model: Type[Any], goal_id: str, record_id: str, data: Dict[str, Any]
    ) -> None:
        async with _factory()() as session:
            seq = (await session.execute(
                select(func.coalesce(func.max(model.seq), 0)).where(model.goal_id == goal_id)
            )).scalar_one()  # fmt: skip
            session.add(model(id=record_id, goal_id=goal_id, seq=int(seq) + 1,
                              data=json.dumps(data, default=str)))  # fmt: skip
            await session.commit()

    async def _list(self, model: Type[Any], goal_id: str) -> List[Dict[str, Any]]:
        async with _factory()() as session:
            rows = (await session.execute(
                select(model).where(model.goal_id == goal_id).order_by(model.seq)
            )).scalars()  # fmt: skip
            return [json.loads(r.data) for r in rows]

    async def add_artifact(self, artifact: Artifact) -> None:
        await self._insert(AgentArtifactRow, artifact.goal_id, artifact.id, asdict(artifact))

    async def artifacts(self, goal_id: str) -> List[Artifact]:
        return [Artifact(**d) for d in await self._list(AgentArtifactRow, goal_id)]

    async def add_task(self, task: Task) -> None:
        await self._insert(AgentTaskRow, task.goal_id, task.id, asdict(task))

    async def finish_task(self, task: Task) -> None:
        async with _factory()() as session:
            row = await session.get(AgentTaskRow, task.id)
            if row is None or json.loads(row.data).get("outcome") != "running":
                raise ValueError(f"task {task.id} is not running: a finished task is never changed")
            row.data = json.dumps(asdict(task), default=str)
            await session.commit()

    async def tasks(self, goal_id: str) -> List[Task]:
        return [Task(**d) for d in await self._list(AgentTaskRow, goal_id)]

    async def add_decision(self, decision: GateDecision) -> None:
        await self._insert(AgentDecisionRow, decision.goal_id, decision.id, asdict(decision))

    async def decisions(self, goal_id: str) -> List[GateDecision]:
        return [GateDecision(**d) for d in await self._list(AgentDecisionRow, goal_id)]


class DatabaseLedger:
    """The runtime's ledger, on the server's database, from a worker thread."""

    def __init__(self, store: AgentStore, loop: asyncio.AbstractEventLoop) -> None:
        self.store = store
        self.loop = loop

    def _run(self, coro: Any) -> Any:
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result()

    def add_goal(self, goal: Goal) -> None:
        self._run(self.store.add_goal(goal))

    def get_goal(self, goal_id: str) -> Goal:
        return self._run(self.store.get_goal(goal_id))  # type: ignore[no-any-return]

    def save_goal(self, goal: Goal) -> None:
        from ducta_server.agents.ledger import now

        goal.updated_at = now()
        self._run(self.store.save_goal(goal))

    def add_artifact(self, artifact: Artifact) -> None:
        self._run(self.store.add_artifact(artifact))

    def artifacts(self, goal_id: str) -> List[Artifact]:
        return self._run(self.store.artifacts(goal_id))  # type: ignore[no-any-return]

    def add_task(self, task: Task) -> None:
        self._run(self.store.add_task(task))

    def finish_task(self, task: Task) -> None:
        self._run(self.store.finish_task(task))

    def tasks(self, goal_id: str) -> List[Task]:
        return self._run(self.store.tasks(goal_id))  # type: ignore[no-any-return]

    def add_decision(self, decision: GateDecision) -> None:
        self._run(self.store.add_decision(decision))

    def decisions(self, goal_id: str) -> List[GateDecision]:
        return self._run(self.store.decisions(goal_id))  # type: ignore[no-any-return]
