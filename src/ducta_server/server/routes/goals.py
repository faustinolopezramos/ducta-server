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

Goals: a person's request carried through the Horizon 1 journey by DUCTA's agents. The Director and the specialists run in a worker thread; the
goal's timeline (tasks, artifacts, decisions) is read back from the ledger. Gates are
passed only here, by a person with the gate's permission.

Starting a goal and advancing it need ``ai.use``; reading one needs ``pipeline.read``;
each gate checks its own permission (``pipeline.write``, ``run.certify``).
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional, Set

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel, Field

from ducta_server.agents import journey
from ducta_server.agents.base import MeteredProvider
from ducta_server.agents.director import Director
from ducta_server.agents.runtime import GATE_ACTIONS, AgentError, Runtime
from ducta_server.agents.specialists import SPECIALISTS
from ducta_server.server.db.stores.agent_store import AgentStore, DatabaseLedger
from ducta_server.server.dependencies import (
    CurrentUserDep,
    WorkspaceManagerDep,
    require_either_permission,
    require_permission,
)

router = APIRouter(prefix="/projects", tags=["Goals"])
READ = [Depends(require_permission("pipeline.read"))]
USE = [Depends(require_permission("ai.use"))]
#: A gate checks its own permission; this keeps out whoever can pass none of them.
DECIDE = [Depends(require_either_permission("pipeline.write", "run.certify"))]
_store = AgentStore()
#: Goals being advanced right now (one advance at a time per goal).
_running: Set[str] = set()


def provider_factory(step: Optional[str] = None) -> Optional[Any]:
    """The configured model, or None when there is none (rules-only Director, model-free
    specialists still work). With *step*, the model that step has of its own
    (``[steps.<step>]`` in ``ai.toml``); one that cannot be used is an error, not a silence."""
    from ducta_server.ai.config import STEPS, load_config
    from ducta_server.ai.providers import make_provider

    try:
        config = load_config()
        provider = make_provider(config)
    except Exception as e:  # noqa: BLE001 — no model is a normal state, said in the timeline
        logger.info("No AI provider for agents: {}", e)
        provider, config = None, None
    if step in STEPS and config is not None and config.steps.get(str(step)):
        return make_provider(load_config(step=step))
    return provider


def _provider_for(move: str, root: Path) -> Optional[Any]:
    return provider_factory(move) if PROVIDER is provider_factory else PROVIDER()


def _director_provider(root: Path) -> Optional[Any]:
    """The Director's model, or None when the project sends nothing to it: the Director then
    follows the journey's rules, and a specialist that needs a model says why it stopped."""
    from ducta_server.ai.errors import AIError
    from ducta_server.ai.policy import require_allowed

    provider = PROVIDER()
    config = getattr(provider, "config", None)
    if config is not None:
        try:
            require_allowed(root, config)
        except AIError as e:
            logger.info("The Director follows the rules: {}", e)
            return None
    return provider


#: Seams for tests: what the server's runtime uses.
SPECIALIST_REGISTRY: Dict[str, Any] = SPECIALISTS
ACTIONS: Dict[str, Callable[..., Dict[str, Any]]] = GATE_ACTIONS
PROVIDER: Callable[[], Optional[Any]] = provider_factory


class GoalIn(BaseModel):
    request: str = Field(min_length=3, max_length=4000)
    env: str = Field(default="dev", max_length=64)
    budget: Dict[str, int] = Field(default_factory=dict)


class DecisionIn(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=4000)


def _person(user: Any, project_id: str) -> Dict[str, Any]:
    """The person behind a goal, with what they may do in *this* project (their global
    roles plus their role here): every task runs with exactly that."""
    return {"id": user.id, "username": user.username,
            "permissions": list(user.project_permissions(project_id))}  # fmt: skip


def _root(manager: Any, project_id: str) -> Path:
    return Path(manager.require_project(project_id).root)


def _runtime(loop: asyncio.AbstractEventLoop) -> Runtime:
    return Runtime(DatabaseLedger(_store, loop), provider_for=_provider_for,
                   specialists=SPECIALIST_REGISTRY, gate_actions=ACTIONS)  # fmt: skip


def _http(error: Exception) -> HTTPException:
    if isinstance(error, AgentError):
        return HTTPException(status_code=error.status, detail=error.message)
    if isinstance(error, KeyError):
        return HTTPException(status_code=404, detail="No such goal")
    from ducta_server.error_status import http_status

    status = http_status(error)
    return HTTPException(status_code=status, detail=str(getattr(error, "message", error)))


async def _goal_of(project_id: str, goal_id: str) -> Any:
    try:
        goal = await _store.get_goal(goal_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="No such goal") from e
    if goal.project_id != project_id:
        raise HTTPException(status_code=404, detail="No such goal")
    return goal


@router.get("/agents/journey", dependencies=READ, summary="The journey, its specialists and gates")
async def journey_info() -> Dict[str, Any]:
    return {
        **journey.describe(),
        "specialists": [
            {
                "name": s.name,
                "description": s.description,
                "uses_model": bool(getattr(s, "uses_model", False)),
            }
            for s in SPECIALIST_REGISTRY.values()
        ],
    }


@router.get("/{project_id}/goals", dependencies=READ, summary="The project's goals")
async def list_goals(project_id: str, manager: WorkspaceManagerDep) -> List[Dict[str, Any]]:
    _root(manager, project_id)
    return [g.to_dict() for g in await _store.goals(project_id)]


@router.post("/{project_id}/goals", dependencies=USE, status_code=201, summary="Start a goal")
async def start_goal(
    project_id: str, body: GoalIn, manager: WorkspaceManagerDep, user: CurrentUserDep
) -> Dict[str, Any]:
    from ducta_server.server.services import quotas

    _root(manager, project_id)
    await quotas.check(user, "goals", "model_tokens")
    loop = asyncio.get_running_loop()
    try:
        goal = await asyncio.to_thread(
            lambda: _runtime(loop).start(
                project_id,
                body.request,
                _person(user, project_id),
                env=body.env,
                budget=body.budget,
            )
        )
    except Exception as e:  # noqa: BLE001
        raise _http(e) from e
    return goal.to_dict()


@router.get("/{project_id}/goals/{goal_id}", dependencies=READ, summary="A goal and its timeline")
async def get_goal(project_id: str, goal_id: str, manager: WorkspaceManagerDep) -> Dict[str, Any]:
    _root(manager, project_id)
    await _goal_of(project_id, goal_id)
    loop = asyncio.get_running_loop()
    status = await asyncio.to_thread(lambda: _runtime(loop).status(goal_id))
    status["running"] = goal_id in _running
    return status


async def _advance(project_id: str, goal_id: str, root: Path) -> None:
    loop = asyncio.get_running_loop()

    def run() -> None:
        runtime = _runtime(loop)
        goal = runtime.ledger.get_goal(goal_id)
        raw = _director_provider(root)
        director = Director(
            MeteredProvider(raw, calls_left=max(goal.budget.max_model_calls - goal.usage.model_calls, 0),
                            tokens_left=max(goal.budget.max_tokens - goal.usage.tokens, 0))
            if raw is not None else None
        )  # fmt: skip
        runtime.advance(goal_id, root, director)
        if director.provider is not None and director.provider.calls:
            goal = runtime.ledger.get_goal(goal_id)
            goal.usage.model_calls += director.provider.calls
            goal.usage.tokens += director.provider.tokens
            runtime.ledger.save_goal(goal)

    try:
        await asyncio.to_thread(run)
    except Exception as e:  # noqa: BLE001 — recorded on the goal; the request already returned
        logger.exception("Advancing goal {} failed", goal_id)
        try:
            goal = await _store.get_goal(goal_id)
            goal.note = f"The agents stopped unexpectedly: {type(e).__name__}: {e}"[:500]
            await _store.save_goal(goal)
        except Exception as note_error:  # noqa: BLE001 — the failure itself is logged above
            logger.warning("Goal {}: could not record why it stopped ({})", goal_id, note_error)
    finally:
        _running.discard(goal_id)


@router.post("/{project_id}/goals/{goal_id}/advance", dependencies=USE, status_code=202,
             summary="Let the Director carry the goal to its next gate")  # fmt: skip
async def advance_goal(
    project_id: str,
    goal_id: str,
    background: BackgroundTasks,
    manager: WorkspaceManagerDep,
    user: CurrentUserDep,
) -> Dict[str, Any]:
    from ducta_server.server.services import quotas

    root = _root(manager, project_id)
    goal = await _goal_of(project_id, goal_id)
    await quotas.check(user, "model_tokens")
    if goal_id in _running:
        raise HTTPException(status_code=409, detail="The agents are already working on this goal.")
    _running.add(goal_id)
    background.add_task(_advance, project_id, goal_id, root)
    return {"goal": goal.to_dict(), "running": True}


@router.post(
    "/{project_id}/goals/{goal_id}/gates/{gate}",
    dependencies=DECIDE,
    summary="A person's decision at a gate",
)
async def decide_gate(
    project_id: str,
    goal_id: str,
    gate: str,
    body: DecisionIn,
    manager: WorkspaceManagerDep,
    user: CurrentUserDep,
) -> Dict[str, Any]:
    root = _root(manager, project_id)
    await _goal_of(project_id, goal_id)
    if goal_id in _running:
        raise HTTPException(
            status_code=409, detail="Wait until the agents finish their current step."
        )
    loop = asyncio.get_running_loop()
    try:
        decided: Dict[str, Any] = await asyncio.to_thread(
            lambda: _runtime(loop).decide(
                goal_id, root, gate, body.decision, _person(user, project_id), body.note
            )
        )
    except Exception as e:  # noqa: BLE001
        raise _http(e) from e
    if gate == "certified" and body.decision == "approved":
        # A certified run refreshes the dashboards that read it.
        from ducta_server.analyst import dashboards
        from ducta_server.server.routes.analyst import scope_for
        from ducta_server.server.routes.data_products import store

        env = str(decided["goal"].get("env", "dev"))
        decided["dashboards"] = await dashboards.refresh_all(
            store, project_id, root, env, scope_for(project_id, root, env, user)
        )
    return decided


@router.post("/{project_id}/goals/{goal_id}/stop", dependencies=USE, summary="Stop a goal")
async def stop_goal(
    project_id: str, goal_id: str, manager: WorkspaceManagerDep, user: CurrentUserDep
) -> Dict[str, Any]:
    _root(manager, project_id)
    await _goal_of(project_id, goal_id)
    loop = asyncio.get_running_loop()
    goal = await asyncio.to_thread(lambda: _runtime(loop).stop(goal_id, _person(user, project_id)))
    return goal.to_dict()


# ── the result wanted, on the project's own rows, before it is approved ──────


class TryIn(BaseModel):
    rows: int = Field(default=20, ge=1, le=100)


@router.post("/{project_id}/goals/{goal_id}/try", dependencies=READ,
             summary="The result wanted, computed on the project's real rows")  # fmt: skip
async def try_goal(
    project_id: str,
    goal_id: str,
    body: TryIn,
    manager: WorkspaceManagerDep,
    user: CurrentUserDep,
) -> Dict[str, Any]:
    import yaml

    from ducta_server.agents.tryout import try_intent
    from ducta_server.data.query.errors import QueryError
    from ducta_server.intent.spec import parse_intent
    from ducta_server.server.services.data_access import (
        check_can_read_rows,
        hidden_columns,
        note_read,
        refuse_hidden,
    )

    root = _root(manager, project_id)
    goal = await _goal_of(project_id, goal_id)
    check_can_read_rows(user, goal.env, root)
    loop = asyncio.get_running_loop()
    artifacts = (await asyncio.to_thread(lambda: _runtime(loop).status(goal_id)))["artifacts"]

    def body_of(kind: str) -> Dict[str, Any]:
        found = [a for a in artifacts if a["kind"] == kind]
        return dict(found[-1]["body"]) if found else {}

    files = body_of("intent").get("files") or {}
    intent = None
    for path, text in files.items():
        name = Path(path).name.removesuffix(".intent.yaml")
        intent, _ = parse_intent(name, yaml.safe_load(text))
    if intent is None:
        raise HTTPException(status_code=409, detail="The result wanted is not written yet.")
    hidden: Set[str] = set()
    for dataset in intent.inputs.values():
        hidden |= await asyncio.to_thread(hidden_columns, user, root, goal.env, dataset)
    relations = body_of("source_facts").get("relationships") or []
    wanted = intent
    try:
        tried: Dict[str, Any] = await asyncio.to_thread(
            lambda: try_intent(
                root,
                goal.env,
                wanted,
                goal.request,
                relations,
                rows=body.rows,
                allow=lambda names: refuse_hidden(names, hidden),
            )  # fmt: skip
        )
    except QueryError as e:
        raise _http(e) from e
    note_read("goal_try", project=project_id, datasets=sorted(intent.inputs.values()))
    return tried


# ── stage cards: each step on sample rows, before and after ─────────────────


class PreviewIn(BaseModel):
    inputs: Dict[str, str] = Field(min_length=1, max_length=10)
    steps: List[Dict[str, Any]] = Field(default_factory=list, max_length=50)
    env: str = Field(default="dev", max_length=64)
    rows: int = Field(default=10, ge=1, le=50)


def preview_steps(root: Path, env: str, inputs: Dict[str, str], steps: List[Dict[str, Any]],
                  rows: int, hidden: Set[str]) -> Dict[str, Any]:  # fmt: skip
    """The node's main input, then the data after each step, on a sample of its inputs.
    Everything is computed by Ducta (query service, stages); values of *hidden* columns
    are masked in the inputs, before any step runs: masking the output by column name let
    a rename or a derived column (``upper(email)``) show them."""
    from ducta import StageError, run_stages

    from ducta_server.connect.columns import jsonable
    from ducta_server.data.locate import locate_dataset
    from ducta_server.data.query.reader import QueryReader
    from ducta_server.design.describe import describe_stages
    from ducta_server.server.services.data_access import mask_frame, mask_rows

    frames: Dict[str, Any] = {}
    for param, dataset in inputs.items():
        with QueryReader([locate_dataset(root, env, dataset)]) as reader:
            frames[param] = mask_frame(reader.sample(500, 0), hidden)

    def table(frame: Any) -> Dict[str, Any]:
        head = [{k: jsonable(v) for k, v in r.items()} for r in frame.head(rows).to_dict("records")]
        return {"columns": [str(c) for c in frame.columns], "rows": mask_rows(head, hidden),
                "total": int(len(frame))}  # fmt: skip

    first = next(iter(inputs))
    out: Dict[str, Any] = {"input": {"name": first, **table(frames[first])}, "steps": []}
    sentences = describe_stages(steps)
    for i in range(len(steps)):
        try:
            result = run_stages(stages=steps[: i + 1], inputs=frames, node_name="preview")
        except StageError as e:
            out["steps"].append({"sentence": sentences[i], "error": e.message})
            break
        out["steps"].append({"sentence": sentences[i], **table(result)})
    return out


@router.post("/{project_id}/stages/preview", dependencies=READ,
             summary="Each declarative step on sample rows, before and after")  # fmt: skip
async def preview_stages(
    project_id: str, body: PreviewIn, manager: WorkspaceManagerDep, user: CurrentUserDep
) -> Dict[str, Any]:
    from ducta_server.data.query.errors import QueryError
    from ducta_server.server.services.data_access import (
        check_can_read_rows,
        hidden_columns,
        note_read,
    )

    root = _root(manager, project_id)
    check_can_read_rows(user, body.env, root)
    hidden: Set[str] = set()
    for dataset in body.inputs.values():
        hidden |= hidden_columns(user, root, body.env, dataset)
    try:
        data = await asyncio.to_thread(
            preview_steps, root, body.env, body.inputs, body.steps, body.rows, hidden
        )
    except QueryError as e:
        raise _http(e) from e
    note_read("stage_preview", project=project_id, datasets=sorted(body.inputs.values()))
    return data
