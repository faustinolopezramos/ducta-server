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

AI ANALYST (ADR 0002, ADR 0006): questions in natural language, answered from the
approved semantic model with read-only, validated, bounded queries.

Permissions:

* ``analyst.ask``: conversations, and questions the analyst's model interprets
  (under the project's AI policy, ``settings.ai``);
* ``analyst.query``: run a plan without a model (``POST /analyst/query``);
* ``understand.read``: what the analyst knows (``GET /analyst/vocabulary``);
* ``analyst.audit`` (admin): every question asked in the project.

Rows of a protected environment take ``data.read.protected``; grouping or filtering by
personal data takes ``data.read.pii``. Every question is audited, answered or not.
"""

from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, status
from loguru import logger
from pydantic import BaseModel, Field

from ducta_server.analyst import agents, answering, vocabulary
from ducta_server.analyst.errors import Ambiguous, Forbidden, Refused, Unsupported
from ducta_server.analyst.plan import InvalidPlan, parse_plan
from ducta_server.server.db.stores.analyst_store import AnalystStore
from ducta_server.server.db.stores.understand_store import UnderstandStore
from ducta_server.server.dependencies import CurrentUserDep, WorkspaceManagerDep, require_permission
from ducta_server.server.routes.understand import _can_read_rows, _catalog, _env, _http, _pii, _root
from ducta_server.understand.errors import TooSlow, UnderstandError

router = APIRouter(prefix="/projects", tags=["Analyst"])

ASK = [Depends(require_permission("analyst.ask"))]
QUERY = [Depends(require_permission("analyst.query"))]
READ = [Depends(require_permission("understand.read"))]
AUDIT = [Depends(require_permission("analyst.audit"))]
_store = AnalystStore()
_understand = UnderstandStore()


def _today() -> date:
    """The server's date: "this month" is computed from it (tests replace it)."""
    return date.today()


class QuestionIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    env: str = "dev"
    #: Ask the model for a one-sentence answer from the aggregated result.
    summarize: bool = True


class ConversationIn(BaseModel):
    title: str = Field(default="", max_length=200)


class PlanIn(BaseModel):
    plan: Dict[str, Any]
    env: str = "dev"


def _is_admin(user: Any) -> bool:
    return "*" in user.permissions


def _owner(user: Any) -> Optional[str]:
    """Whose conversations a person may open: their own; an admin, everyone's."""
    return None if _is_admin(user) else user.id


async def _scope(project_id: str, root: Path, env: str, user: Any) -> answering.Scope:
    catalog = _catalog(root)
    with _http():
        stored = await _understand.latest_profiles(project_id, env)
        objects = await _understand.objects(project_id)
        links = await _understand.relationships(project_id, status="confirmed")
    pii = {name: _pii(entry) for name, entry in catalog.items()}
    return answering.Scope(
        project_root=root,
        env=env,
        vocabulary=vocabulary.build(objects, links, stored, pii),
        today=_today(),
        can_read_pii=user.has_permission("data.read.pii"),
    )


def scope_for(
    project_id: str, root: Path, env: str, user: Any
) -> Callable[[], Awaitable[answering.Scope]]:
    """A builder of the scope *user*'s questions run with (data products, dashboards)."""

    async def build() -> answering.Scope:
        return await _scope(project_id, root, env, user)

    return build


def _outcome(error: Exception) -> Tuple[str, str]:
    """``(audit status, message)`` of a question that was not answered."""
    message = getattr(error, "message", None) or str(error)
    if isinstance(error, Refused):
        return "refused", message
    if isinstance(error, Forbidden):
        return "forbidden", message
    if isinstance(error, (Unsupported, InvalidPlan)):
        problems = getattr(error, "problems", None)
        return "unsupported", "; ".join(problems) if problems else message
    if isinstance(error, Ambiguous):
        return "clarify", message
    if isinstance(error, TooSlow):
        return "too_slow", message
    return "error", message


async def _audit(
    project_id: str, user: Any, env: str, status_: str, trace: Dict[str, Any], *,
    question: Optional[str] = None, conversation_id: Optional[str] = None,
    error: Optional[str] = None, answer: Optional[Dict[str, Any]] = None,
) -> Optional[str]:  # fmt: skip
    """Record the question; an audit that cannot be written is logged, never silent."""
    hashes = dict((answer or {}).get("hashes") or {})
    if question is not None:
        hashes["question"] = answering.digest(question)
    try:
        return await _store.record(
            project_id, user, analyst=agents.DataAnalyst.name, env=env, status=status_,
            question=question, conversation_id=conversation_id,
            provider=trace.get("provider"), model=trace.get("model"), sql=trace.get("sql"),
            error=error, rows=trace.get("rows"), duration_ms=trace.get("duration_ms"),
            details={
                "interpretation": trace.get("interpretation"), "plan": trace.get("plan"),
                "checks": trace.get("checks"), "datasets": trace.get("datasets"),
                "hashes": hashes,
            },
        )  # fmt: skip
    except UnderstandError:
        raise
    except Exception as e:  # noqa: BLE001
        logger.error("Analyst audit record failed for project {}: {}", project_id, e)
        raise HTTPException(status_code=503, detail="The question could not be audited.") from e


def _unexpected(error: Exception) -> str:
    """What a person reads about a failure nobody planned for (the log has the rest)."""
    first = (str(error).strip().splitlines() or [type(error).__name__])[0][:300]
    return f"The question could not be answered: {first}"


def _failed(
    question: Optional[str], status_: str, message: str, error: Exception
) -> Dict[str, Any]:
    answer: Dict[str, Any] = {"status": status_, "question": question, "error": message}
    if isinstance(error, Unsupported) and error.suggestions:
        answer["suggestions"] = error.suggestions
    if isinstance(error, Ambiguous):
        answer["clarify"] = {"question": message, "options": error.options}
    return answer


# ── what the analyst knows ──────────────────────────────────────────────────


@router.get(
    "/{project_id}/analyst/vocabulary",
    dependencies=READ,
    summary="The approved metrics and dimensions the analyst answers with",
)
async def get_vocabulary(
    project_id: str, manager: WorkspaceManagerDep, current_user: CurrentUserDep, env: str = "dev"
) -> Dict[str, Any]:
    root = _root(manager, project_id)
    scope = await _scope(project_id, root, _env(env), current_user)
    vocab = scope.vocabulary
    return {
        "metrics": [
            {
                "name": m.name,
                "formula": m.formula,
                "unit": m.body.get("unit"),
                "description": m.body.get("description", ""),
                "dated": bool(m.body.get("time_column") or m.body.get("expression")),
                "synonyms": m.body.get("synonyms", []),
            }
            for m in vocab.metrics.values()
        ],
        "dimensions": [
            {"name": d.name, "dataset": d.dataset, "columns": d.columns}
            for d in vocab.dimensions.values()
        ],
        "ambiguous": vocab.ambiguous,
        "relationships": len(vocab.relationships),
        "datasets": sorted(vocab.columns),
    }


# ── a plan, without a model ─────────────────────────────────────────────────


@router.post(
    "/{project_id}/analyst/query",
    dependencies=QUERY,
    summary="Answer a plan (no model): compiled, validated, read-only",
)
async def run_plan(
    project_id: str, body: PlanIn, manager: WorkspaceManagerDep, current_user: CurrentUserDep
) -> Dict[str, Any]:
    root = _root(manager, project_id)
    env = _env(body.env)
    _can_read_rows(current_user, env, root)
    scope = await _scope(project_id, root, env, current_user)
    trace: Dict[str, Any] = {"plan": body.plan}
    try:
        plan = parse_plan(body.plan)
        answer = await asyncio.to_thread(answering.answer_plan, plan, scope, trace)
    except (UnderstandError, InvalidPlan) as e:
        status_, message = _outcome(e)
        await _audit(project_id, current_user, env, status_, trace, error=message)
        code = getattr(e, "status", 422)
        detail: Any = {"problems": e.problems} if isinstance(e, InvalidPlan) else message
        if isinstance(e, Unsupported) and e.suggestions:
            detail = {"message": message, "suggestions": e.suggestions}
        raise HTTPException(status_code=code, detail=detail) from e
    except Exception as e:  # noqa: BLE001 — a failure is audited, then reported
        logger.exception("Analyst plan failed in project {}", project_id)
        await _audit(project_id, current_user, env, "error", trace, error=_unexpected(e))
        raise HTTPException(status_code=500, detail=_unexpected(e)) from e
    answer["audit_id"] = await _audit(
        project_id, current_user, env, "answered", trace, answer=answer
    )
    return answer


# ── conversations ───────────────────────────────────────────────────────────


@router.get("/{project_id}/analyst/conversations", dependencies=ASK, summary="My conversations")
async def list_conversations(
    project_id: str, manager: WorkspaceManagerDep, current_user: CurrentUserDep,
    everyone: bool = Query(default=False, description="Everyone's (admin only)"),
) -> List[Dict[str, Any]]:  # fmt: skip
    _root(manager, project_id)
    if everyone and not _is_admin(current_user):
        raise HTTPException(status_code=403, detail="Only an admin sees everyone's conversations.")
    with _http():
        return await _store.conversations(project_id, None if everyone else current_user.id)


@router.post(
    "/{project_id}/analyst/conversations",
    dependencies=ASK,
    status_code=status.HTTP_201_CREATED,
    summary="Start a conversation",
)
async def create_conversation(
    project_id: str, manager: WorkspaceManagerDep, current_user: CurrentUserDep,
    body: Optional[ConversationIn] = None,
) -> Dict[str, Any]:  # fmt: skip
    _root(manager, project_id)
    with _http():
        return await _store.create_conversation(
            project_id, current_user, body.title if body else ""
        )


@router.get(
    "/{project_id}/analyst/conversations/{conversation_id}",
    dependencies=ASK,
    summary="A conversation and its answers",
)
async def get_conversation(
    project_id: str, conversation_id: str, manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
) -> Dict[str, Any]:  # fmt: skip
    _root(manager, project_id)
    with _http():
        return await _store.conversation(project_id, conversation_id, _owner(current_user))


@router.delete(
    "/{project_id}/analyst/conversations/{conversation_id}",
    dependencies=ASK,
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a conversation (its audit records stay)",
)
async def delete_conversation(
    project_id: str, conversation_id: str, manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
) -> None:  # fmt: skip
    _root(manager, project_id)
    with _http():
        await _store.delete_conversation(project_id, conversation_id, _owner(current_user))


@router.post(
    "/{project_id}/analyst/conversations/{conversation_id}/ask",
    dependencies=ASK,
    summary="Ask the analyst a question",
)
async def ask(
    project_id: str, conversation_id: str, body: QuestionIn, manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
) -> Dict[str, Any]:  # fmt: skip
    from ducta_server.ai.errors import AIError
    from ducta_server.server.services import quotas
    from ducta_server.understand import suggest

    await quotas.check(current_user, "questions")
    root = _root(manager, project_id)
    env = _env(body.env)
    _can_read_rows(current_user, env, root)
    with _http():
        # Only the owner asks in a conversation, an admin included: it is their history.
        conversation = await _store.conversation(project_id, conversation_id, current_user.id)
    history = [
        {"question": m["question"], "plan": m["answer"].get("plan")}
        for m in conversation["messages"]
        if m["status"] == "answered"
    ]
    scope = await _scope(project_id, root, env, current_user)
    trace: Dict[str, Any] = {}
    question = body.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Write a question.")
    try:
        provider, provider_name = suggest.provider_for(root)
    except AIError as e:
        await _audit(project_id, current_user, env, "error", trace, question=question,
                     conversation_id=conversation_id, error=str(e))  # fmt: skip
        raise HTTPException(status_code=getattr(e, "http_status", 409), detail=str(e)) from e

    context = agents.AnalystContext(
        scope=scope, provider=provider, provider_name=provider_name, history=history,
        summarize=body.summarize, trace=trace,
    )  # fmt: skip
    try:
        answer = await asyncio.to_thread(agents.get().answer, question, context)
        status_, error = answer["status"], answer.get("reason")
    except (UnderstandError, InvalidPlan) as e:
        status_, error = _outcome(e)
        answer = _failed(question, status_, error, e)
    except AIError as e:
        status_, error = "error", str(e)
        answer = {"status": "error", "question": question, "error": f"The AI model failed: {e}"}
    except Exception as e:  # noqa: BLE001 — audited and shown as an answer, never a bare 500
        logger.exception("Analyst question failed in project {}", project_id)
        status_, error = "error", _unexpected(e)
        answer = {"status": "error", "question": question, "error": error}
    if status_ != "answered":
        answer.setdefault("plan", trace.get("plan"))
    audit_id = await _audit(
        project_id, current_user, env, status_, trace, question=question,
        conversation_id=conversation_id, error=error, answer=answer,
    )  # fmt: skip
    answer["audit_id"] = audit_id
    with _http():
        message = await _store.add_message(
            project_id, conversation_id, current_user.id, question=question, status=status_,
            answer=answer, audit_id=audit_id,
        )  # fmt: skip
    logger.info(
        "Analyst question in project {} by {}: {}", project_id, current_user.username, status_
    )
    return message


# ── audit ───────────────────────────────────────────────────────────────────


@router.get(
    "/{project_id}/analyst/audit",
    dependencies=AUDIT,
    summary="Every question asked in the project (admin)",
)
async def get_audit(
    project_id: str, manager: WorkspaceManagerDep, limit: int = Query(default=200, ge=1, le=1000)
) -> List[Dict[str, Any]]:
    _root(manager, project_id)
    with _http():
        return await _store.audit(project_id, limit)
