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

The analyst's records: conversations (one person's, in one project), their messages,
and the audit of every question. The audit is insert-only and outlives a deleted
conversation.
"""

from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional, cast

from sqlalchemy import delete, func, select

from ducta_server.server.db.models import AnalystAuditRow, AnalystConversationRow, AnalystMessageRow
from ducta_server.server.db.stores.understand_store import _factory, _now, _utc
from ducta_server.understand.errors import NotFound

TITLE_LENGTH = 80


def _conversation(row: AnalystConversationRow) -> Dict[str, Any]:
    return {
        "id": row.id,
        "title": row.title,
        "user_id": row.user_id,
        "username": row.username,
        "created_at": _utc(row.created_at),
        "updated_at": _utc(row.updated_at),
    }


def _message(row: AnalystMessageRow) -> Dict[str, Any]:
    return {
        "id": row.id,
        "number": row.number,
        "question": row.question,
        "status": row.status,
        "answer": row.answer,
        "audit_id": row.audit_id,
        "created_at": _utc(row.created_at),
    }


def _audit(row: AnalystAuditRow) -> Dict[str, Any]:
    return {
        "id": row.id,
        "user_id": row.user_id,
        "username": row.username,
        "organization_id": row.organization_id,
        "conversation_id": row.conversation_id,
        "analyst": row.analyst,
        "env": row.env,
        "question": row.question,
        "provider": row.provider,
        "model": row.model,
        "sql": row.sql,
        "status": row.status,
        "error": row.error,
        "rows": row.rows,
        "duration_ms": row.duration_ms,
        "details": row.details,
        "created_at": _utc(row.created_at),
    }


class AnalystStore:
    """Every read is scoped to a project, and a conversation to its owner."""

    async def create_conversation(
        self, project_id: str, user: Any, title: str = ""
    ) -> Dict[str, Any]:
        row = AnalystConversationRow(
            id=uuid.uuid4().hex,
            project_id=project_id,
            organization_id=getattr(user, "organization_id", None) or "org_default",
            user_id=user.id,
            username=user.username,
            title=title[:TITLE_LENGTH],
        )
        async with _factory()() as session:
            session.add(row)
            await session.commit()
            return _conversation(row)

    async def conversations(
        self, project_id: str, user_id: Optional[str], limit: int = 100
    ) -> List[Dict[str, Any]]:
        """The project's conversations of *user_id* (every person's when ``None``)."""
        async with _factory()() as session:
            query = select(AnalystConversationRow).where(
                AnalystConversationRow.project_id == project_id
            )
            if user_id is not None:
                query = query.where(AnalystConversationRow.user_id == user_id)
            rows = (
                await session.execute(
                    query.order_by(AnalystConversationRow.updated_at.desc()).limit(limit)
                )
            ).scalars()
            return [_conversation(r) for r in rows]

    async def _owned(
        self, session: Any, project_id: str, conversation_id: str, user_id: Optional[str]
    ) -> AnalystConversationRow:
        row = await session.get(AnalystConversationRow, conversation_id)
        if (
            row is None
            or row.project_id != project_id
            or (user_id is not None and row.user_id != user_id)
        ):
            # Someone else's conversation is "not found", not "forbidden": it is not theirs to know of.
            raise NotFound(f"No conversation {conversation_id}.")
        return cast(AnalystConversationRow, row)

    async def conversation(
        self, project_id: str, conversation_id: str, user_id: Optional[str]
    ) -> Dict[str, Any]:
        async with _factory()() as session:
            row = await self._owned(session, project_id, conversation_id, user_id)
            messages = (
                await session.execute(
                    select(AnalystMessageRow)
                    .where(AnalystMessageRow.conversation_id == row.id)
                    .order_by(AnalystMessageRow.number)
                )
            ).scalars()
            out = _conversation(row)
            out["messages"] = [_message(m) for m in messages]
            return out

    async def delete_conversation(
        self, project_id: str, conversation_id: str, user_id: Optional[str]
    ) -> None:
        async with _factory()() as session:
            row = await self._owned(session, project_id, conversation_id, user_id)
            await session.execute(
                delete(AnalystMessageRow).where(AnalystMessageRow.conversation_id == row.id)
            )
            await session.delete(row)
            await session.commit()

    async def add_message(
        self,
        project_id: str,
        conversation_id: str,
        user_id: Optional[str],
        *,
        question: str,
        status: str,
        answer: Dict[str, Any],
        audit_id: Optional[str],
    ) -> Dict[str, Any]:
        async with _factory()() as session:
            conv = await self._owned(session, project_id, conversation_id, user_id)
            last = (
                await session.execute(
                    select(func.max(AnalystMessageRow.number)).where(
                        AnalystMessageRow.conversation_id == conv.id
                    )
                )
            ).scalar()
            row = AnalystMessageRow(
                id=uuid.uuid4().hex,
                conversation_id=conv.id,
                number=int(last or 0) + 1,
                question=question,
                status=status,
                audit_id=audit_id,
            )
            row.answer = answer
            if not conv.title:
                conv.title = question[:TITLE_LENGTH]
            conv.updated_at = _now()
            session.add(row)
            await session.commit()
            return _message(row)

    async def record(
        self,
        project_id: str,
        user: Any,
        *,
        analyst: str,
        env: str,
        status: str,
        question: Optional[str] = None,
        conversation_id: Optional[str] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        sql: Optional[str] = None,
        error: Optional[str] = None,
        rows: Optional[int] = None,
        duration_ms: Optional[int] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Audit one question; returns the record's id."""
        row = AnalystAuditRow(
            id=uuid.uuid4().hex,
            project_id=project_id,
            organization_id=getattr(user, "organization_id", None) or "org_default",
            user_id=user.id,
            username=user.username,
            conversation_id=conversation_id,
            analyst=analyst,
            env=env,
            question=question,
            provider=provider,
            model=model,
            sql=sql,
            status=status,
            error=error,
            rows=rows,
            duration_ms=duration_ms,
        )
        row.details = details or {}
        async with _factory()() as session:
            session.add(row)
            await session.commit()
            return row.id

    async def audit(self, project_id: str, limit: int = 200) -> List[Dict[str, Any]]:
        async with _factory()() as session:
            rows = (
                await session.execute(
                    select(AnalystAuditRow)
                    .where(AnalystAuditRow.project_id == project_id)
                    .order_by(AnalystAuditRow.created_at.desc())
                    .limit(limit)
                )
            ).scalars()
            return [_audit(r) for r in rows]
