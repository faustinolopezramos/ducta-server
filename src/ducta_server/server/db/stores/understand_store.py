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

UNDERSTAND's records (ADR 0003): profiles, relationships, the semantic model.

Profiles and revisions are append-only. A revision is created as ``draft`` (by a person)
or ``suggested`` (by a model or by discovery) — never ``approved``: only
:meth:`UnderstandStore.decide_revision` approves, and it refuses the revision's own
author unless they are an admin. That is what keeps a model's output from ever becoming
an official definition by itself.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ducta_server.server.db.models import (
    DatasetProfileRow,
    RelationshipRow,
    SemanticObjectRow,
    SemanticRevisionRow,
)
from ducta_server.server.db.session import get_session_factory
from ducta_server.understand.errors import Conflict, NotFound, StoreUnavailable

#: The statuses a new revision may have; ``approved`` is reached only by a decision.
NEW_REVISION_STATUSES = ("draft", "suggested")
RELATIONSHIP_STATUSES = ("suggested", "confirmed", "rejected")


def _factory() -> Any:
    factory = get_session_factory()
    if factory is None:
        raise StoreUnavailable(
            "Understand needs the server's database: start the server with `ducta-server ui` "
            "(SQLite by default) or set DATABASE_URL."
        )
    return factory


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _utc(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat().replace("+00:00", "Z")


def _profile(row: DatasetProfileRow, full: bool = True) -> Dict[str, Any]:
    out = {
        "id": row.id,
        "dataset": row.dataset,
        "env": row.env,
        "fingerprint": row.fingerprint,
        "sampled": row.sampled,
        "created_by": row.created_by,
        "created_at": _utc(row.created_at),
    }
    if full:
        out["profile"] = row.profile
    return out


def _relationship(row: RelationshipRow) -> Dict[str, Any]:
    return {
        "id": row.id,
        "from_dataset": row.from_dataset,
        "from_column": row.from_column,
        "to_dataset": row.to_dataset,
        "to_column": row.to_column,
        "cardinality": row.cardinality,
        "status": row.status,
        "origin": row.origin,
        "confidence": row.confidence,
        "evidence": row.evidence,
        "model": row.model,
        "created_by": row.created_by,
        "created_at": _utc(row.created_at),
        "decided_by": row.decided_by,
        "decided_at": _utc(row.decided_at),
        "reason": row.reason,
    }


def _revision(row: SemanticRevisionRow) -> Dict[str, Any]:
    return {
        "number": row.number,
        "body": row.body,
        "origin": row.origin,
        "provider": row.provider,
        "model": row.model,
        "author_id": row.author_id,
        "author": row.author_name,
        "reason": row.reason,
        "status": row.status,
        "decided_by": row.decided_by,
        "decided_at": _utc(row.decided_at),
        "decision_note": row.decision_note,
        "created_at": _utc(row.created_at),
    }


def _object(row: SemanticObjectRow, revisions: Dict[int, SemanticRevisionRow]) -> Dict[str, Any]:
    current = revisions.get(row.current_revision)
    approved = revisions.get(row.approved_revision) if row.approved_revision else None
    return {
        "id": row.id,
        "kind": row.kind,
        "name": row.name,
        "state": row.state,
        "current_revision": row.current_revision,
        "approved_revision": row.approved_revision,
        "current": _revision(current) if current else None,
        "approved": _revision(approved) if approved else None,
        "updated_at": _utc(row.updated_at),
    }


class UnderstandStore:
    """Every read and write is scoped to one project."""

    # ── profiles ─────────────────────────────────────────────────────────────

    async def add_profile(
        self,
        project_id: str,
        dataset: str,
        env: str,
        profile: Dict[str, Any],
        created_by: Optional[str],
    ) -> Dict[str, Any]:
        row = DatasetProfileRow(
            id=uuid.uuid4().hex,
            project_id=project_id,
            dataset=dataset,
            env=env,
            fingerprint=str(profile.get("fingerprint") or ""),
            sampled=bool(profile.get("sampled")),
            created_by=created_by,
        )
        row.profile = profile
        async with _factory()() as session:
            session.add(row)
            await session.commit()
            return _profile(row)

    async def latest_profile(
        self, project_id: str, dataset: str, env: str
    ) -> Optional[Dict[str, Any]]:
        async with _factory()() as session:
            row = (
                await session.execute(
                    select(DatasetProfileRow)
                    .where(
                        DatasetProfileRow.project_id == project_id,
                        DatasetProfileRow.dataset == dataset,
                        DatasetProfileRow.env == env,
                    )
                    .order_by(DatasetProfileRow.created_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            return _profile(row) if row else None

    async def profile(self, project_id: str, profile_id: str) -> Dict[str, Any]:
        async with _factory()() as session:
            row = await session.get(DatasetProfileRow, profile_id)
            if row is None or row.project_id != project_id:
                raise NotFound(f"No profile {profile_id} in this project.")
            return _profile(row)

    async def history(
        self, project_id: str, dataset: str, env: str, limit: int = 50
    ) -> List[Dict[str, Any]]:
        async with _factory()() as session:
            rows = (
                await session.execute(
                    select(DatasetProfileRow)
                    .where(
                        DatasetProfileRow.project_id == project_id,
                        DatasetProfileRow.dataset == dataset,
                        DatasetProfileRow.env == env,
                    )
                    .order_by(DatasetProfileRow.created_at.desc())
                    .limit(limit)
                )
            ).scalars()
            return [_profile(r, full=False) for r in rows]

    async def latest_profiles(self, project_id: str, env: str) -> Dict[str, Dict[str, Any]]:
        """``{dataset: stored profile}``, the newest of each dataset."""
        async with _factory()() as session:
            newest = (
                select(
                    DatasetProfileRow.dataset, func.max(DatasetProfileRow.created_at).label("at")
                )
                .where(DatasetProfileRow.project_id == project_id, DatasetProfileRow.env == env)
                .group_by(DatasetProfileRow.dataset)
                .subquery()
            )
            rows = (
                await session.execute(
                    select(DatasetProfileRow)
                    .join(
                        newest,
                        (DatasetProfileRow.dataset == newest.c.dataset)
                        & (DatasetProfileRow.created_at == newest.c.at),
                    )
                    .where(DatasetProfileRow.project_id == project_id, DatasetProfileRow.env == env)
                )
            ).scalars()
            return {r.dataset: _profile(r) for r in rows}

    # ── relationships ────────────────────────────────────────────────────────

    async def suggest_relationships(
        self,
        project_id: str,
        candidates: Iterable[Dict[str, Any]],
        *,
        origin: str,
        created_by: Optional[str],
        model: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Record *candidates* as ``suggested``; a decided relationship is left as decided."""
        out = []
        async with _factory()() as session:
            for c in candidates:
                row = (
                    await session.execute(
                        select(RelationshipRow).where(
                            RelationshipRow.project_id == project_id,
                            RelationshipRow.from_dataset == c["from_dataset"],
                            RelationshipRow.from_column == c["from_column"],
                            RelationshipRow.to_dataset == c["to_dataset"],
                            RelationshipRow.to_column == c["to_column"],
                        )
                    )
                ).scalar_one_or_none()
                if row is None:
                    row = RelationshipRow(
                        id=uuid.uuid4().hex,
                        project_id=project_id,
                        from_dataset=c["from_dataset"],
                        from_column=c["from_column"],
                        to_dataset=c["to_dataset"],
                        to_column=c["to_column"],
                        status="suggested",
                        origin=origin,
                        created_by=created_by,
                        model=model,
                    )
                    session.add(row)
                elif row.status != "suggested":
                    out.append(_relationship(row))
                    continue
                row.cardinality = c.get("cardinality") or "many_to_one"
                row.confidence = c.get("confidence")
                row.evidence = c.get("evidence") or []
                out.append(row)
            await session.commit()
            return [r if isinstance(r, dict) else _relationship(r) for r in out]

    async def relationships(
        self, project_id: str, status: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        async with _factory()() as session:
            query = select(RelationshipRow).where(RelationshipRow.project_id == project_id)
            if status:
                query = query.where(RelationshipRow.status == status)
            rows = (
                await session.execute(query.order_by(RelationshipRow.confidence.desc()))
            ).scalars()
            return [_relationship(r) for r in rows]

    async def decide_relationship(
        self,
        project_id: str,
        relationship_id: str,
        status: str,
        decider: str,
        reason: Optional[str],
    ) -> Dict[str, Any]:
        if status not in ("confirmed", "rejected"):
            raise ValueError(status)
        async with _factory()() as session:
            row = await session.get(RelationshipRow, relationship_id)
            if row is None or row.project_id != project_id:
                raise NotFound(f"No relationship {relationship_id} in this project.")
            row.status, row.decided_by, row.decided_at, row.reason = status, decider, _now(), reason
            await session.commit()
            return _relationship(row)

    # ── the semantic model ───────────────────────────────────────────────────

    async def _object_row(self, session: Any, project_id: str, object_id: str) -> SemanticObjectRow:
        row: Optional[SemanticObjectRow] = await session.get(SemanticObjectRow, object_id)
        if row is None or row.project_id != project_id:
            raise NotFound(f"No definition {object_id} in this project.")
        return row

    async def _revisions(
        self, session: Any, object_ids: List[str]
    ) -> Dict[str, Dict[int, SemanticRevisionRow]]:
        out: Dict[str, Dict[int, SemanticRevisionRow]] = {}
        if not object_ids:
            return out
        rows = (
            await session.execute(
                select(SemanticRevisionRow).where(SemanticRevisionRow.object_id.in_(object_ids))
            )
        ).scalars()
        for r in rows:
            out.setdefault(r.object_id, {})[r.number] = r
        return out

    async def create_object(
        self,
        project_id: str,
        *,
        kind: str,
        name: str,
        body: Dict[str, Any],
        status: str,
        origin: str,
        author_id: Optional[str],
        author_name: Optional[str],
        reason: Optional[str] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
    ) -> Dict[str, Any]:
        if status not in NEW_REVISION_STATUSES:
            raise ValueError(f"a new revision is draft or suggested, not {status}")
        obj = SemanticObjectRow(
            id=uuid.uuid4().hex, project_id=project_id, kind=kind, name=name.strip(),
            key=name.strip().lower(), current_revision=1,
        )  # fmt: skip
        revision = SemanticRevisionRow(
            id=uuid.uuid4().hex, object_id=obj.id, number=1, origin=origin, provider=provider,
            model=model, author_id=author_id, author_name=author_name, reason=reason, status=status,
        )  # fmt: skip
        revision.body = body
        async with _factory()() as session:
            session.add(obj)
            try:
                await session.flush()
            except IntegrityError as e:
                raise Conflict(f"This project already has a {kind} named '{name}'.") from e
            session.add(revision)
            await session.commit()
            return _object(obj, {1: revision})

    async def add_revision(
        self,
        project_id: str,
        object_id: str,
        *,
        body: Dict[str, Any],
        status: str,
        origin: str,
        author_id: Optional[str],
        author_name: Optional[str],
        reason: Optional[str] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
    ) -> Dict[str, Any]:
        if status not in NEW_REVISION_STATUSES:
            raise ValueError(f"a new revision is draft or suggested, not {status}")
        async with _factory()() as session:
            obj = await self._object_row(session, project_id, object_id)
            if obj.state == "deprecated":
                raise Conflict(f"'{obj.name}' is deprecated: create a new definition instead.")
            number = obj.current_revision + 1
            revision = SemanticRevisionRow(
                id=uuid.uuid4().hex, object_id=obj.id, number=number, origin=origin,
                provider=provider, model=model, author_id=author_id, author_name=author_name,
                reason=reason, status=status,
            )  # fmt: skip
            revision.body = body
            session.add(revision)
            obj.current_revision = number
            obj.updated_at = _now()
            await session.commit()
            revisions = (await self._revisions(session, [obj.id]))[obj.id]
            return _object(obj, revisions)

    async def decide_revision(
        self,
        project_id: str,
        object_id: str,
        number: int,
        *,
        approve: bool,
        decider_id: str,
        decider_name: str,
        decider_is_admin: bool,
        note: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Approve or reject revision *number*. Its author cannot, unless an admin."""
        async with _factory()() as session:
            obj = await self._object_row(session, project_id, object_id)
            revisions = (await self._revisions(session, [obj.id])).get(obj.id, {})
            revision = revisions.get(number)
            if revision is None:
                raise NotFound(f"'{obj.name}' has no revision {number}.")
            if revision.status not in NEW_REVISION_STATUSES:
                raise Conflict(f"Revision {number} of '{obj.name}' is already {revision.status}.")
            if approve and revision.author_id == decider_id and not decider_is_admin:
                raise Conflict(
                    "You wrote this revision: another person with the approve permission "
                    "(an operator or an admin) approves it."
                )
            if approve and obj.state == "deprecated":
                raise Conflict(f"'{obj.name}' is deprecated.")
            revision.status = "approved" if approve else "rejected"
            revision.decided_by, revision.decided_at, revision.decision_note = (
                decider_name,
                _now(),
                note,
            )
            if approve:
                obj.approved_revision = number
                obj.state = "active"
            obj.updated_at = _now()
            await session.commit()
            return _object(obj, revisions)

    async def set_state(self, project_id: str, object_id: str, state: str) -> Dict[str, Any]:
        if state not in ("active", "deprecated", "stale"):
            raise ValueError(state)
        async with _factory()() as session:
            obj = await self._object_row(session, project_id, object_id)
            obj.state = state
            obj.updated_at = _now()
            await session.commit()
            revisions = (await self._revisions(session, [obj.id])).get(obj.id, {})
            return _object(obj, revisions)

    async def objects(self, project_id: str, kind: Optional[str] = None) -> List[Dict[str, Any]]:
        async with _factory()() as session:
            query = select(SemanticObjectRow).where(SemanticObjectRow.project_id == project_id)
            if kind:
                query = query.where(SemanticObjectRow.kind == kind)
            rows = list(
                (
                    await session.execute(
                        query.order_by(SemanticObjectRow.kind, SemanticObjectRow.key)
                    )
                ).scalars()
            )
            revisions = await self._revisions(session, [r.id for r in rows])
            return [_object(r, revisions.get(r.id, {})) for r in rows]

    async def get_object(self, project_id: str, object_id: str) -> Dict[str, Any]:
        async with _factory()() as session:
            obj = await self._object_row(session, project_id, object_id)
            revisions = (await self._revisions(session, [obj.id])).get(obj.id, {})
            out = _object(obj, revisions)
            out["revisions"] = [_revision(revisions[n]) for n in sorted(revisions, reverse=True)]
            return out
