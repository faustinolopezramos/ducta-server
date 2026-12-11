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
under the License.SPDX-License-Identifier: Apache-2.0

The data sources of each project (CONNECT), in the server's database.

Unlike the execution history, sources are not optional bookkeeping: without a database
a source would vanish on restart, so every method refuses (503) instead of skipping.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ducta_server.connect.errors import ConnectError, RegistryUnavailable, SourceNotFound
from ducta_server.server.db.models import SourceRow
from ducta_server.server.db.session import get_session_factory

#: The fields a caller may change.
_UPDATABLE = {
    "name",
    "description",
    "status",
    "config",
    "secret",
    "details",
    "scope",
    "connection_id",
}


def _factory() -> Any:
    factory = get_session_factory()
    if factory is None:
        raise RegistryUnavailable(
            "Sources need the server's database: start the server with `ducta-server ui` "
            "(SQLite by default) or set DATABASE_URL."
        )
    return factory


def _utc(value: Optional[datetime]) -> Optional[datetime]:
    """SQLite gives the stored UTC time back without its zone: say it, or browsers read
    it as their local time."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _detached(row: SourceRow) -> Dict[str, Any]:
    return {
        "id": row.id,
        "project_id": row.project_id,
        "name": row.name,
        "slug": row.slug,
        "kind": row.kind,
        "description": row.description,
        "owner_id": row.owner_id,
        "owner_name": row.owner_name,
        "status": row.status,
        "config": row.config,
        "has_credentials": bool(row.secret) or bool(row.connection_id),
        "details": row.details,
        "connection_id": row.connection_id,
        "scope": row.scope,
        "created_at": _utc(row.created_at),
        "updated_at": _utc(row.updated_at),
    }


class SourceStore:
    """CRUD for :class:`SourceRow`; every read and write is scoped to one project."""

    async def create(
        self,
        project_id: str,
        *,
        name: str,
        slug: str,
        kind: str,
        description: Optional[str],
        owner_id: Optional[str],
        owner_name: Optional[str],
        status: str = "draft",
        config: Optional[Dict[str, Any]] = None,
        secret: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        connection_id: Optional[str] = None,
        scope: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        row = SourceRow(
            connection_id=connection_id,
            id=uuid.uuid4().hex,
            project_id=project_id,
            name=name,
            slug=slug,
            kind=kind,
            description=description,
            owner_id=owner_id,
            owner_name=owner_name,
            status=status,
            secret=secret,
        )
        row.config = config or {}
        row.details = details or {}
        row.scope = scope or {}
        async with _factory()() as session:
            session.add(row)
            try:
                await session.commit()
            except IntegrityError as e:
                raise ConnectError(
                    f"This project already has a source named '{slug}': choose another name.",
                    status=409,
                ) from e
            return _detached(row)

    async def _row(self, session: Any, project_id: str, source_id: str) -> SourceRow:
        row: Optional[SourceRow] = await session.get(SourceRow, source_id)
        if row is None or row.project_id != project_id:
            raise SourceNotFound(f"No source {source_id} in this project.")
        return row

    async def get(self, project_id: str, source_id: str) -> Dict[str, Any]:
        async with _factory()() as session:
            return _detached(await self._row(session, project_id, source_id))

    async def secret(self, project_id: str, source_id: str) -> Optional[str]:
        """The ciphertext of a source's credentials (never in :meth:`get`)."""
        async with _factory()() as session:
            return (await self._row(session, project_id, source_id)).secret

    async def list(self, project_id: str) -> List[Dict[str, Any]]:
        async with _factory()() as session:
            rows = (
                await session.execute(
                    select(SourceRow)
                    .where(SourceRow.project_id == project_id)
                    .order_by(SourceRow.created_at.desc())
                )
            ).scalars()
            return [_detached(r) for r in rows]

    async def slugs(self, project_id: str) -> List[str]:
        async with _factory()() as session:
            result = await session.execute(
                select(SourceRow.slug).where(SourceRow.project_id == project_id)
            )
            return [s for (s,) in result.all()]

    async def update(self, project_id: str, source_id: str, **fields: Any) -> Dict[str, Any]:
        unknown = set(fields) - _UPDATABLE
        if unknown:
            raise ValueError(f"not updatable: {sorted(unknown)}")
        async with _factory()() as session:
            row = await self._row(session, project_id, source_id)
            for name, value in fields.items():
                setattr(row, name, value)
            row.updated_at = datetime.now(timezone.utc)
            await session.commit()
            return _detached(row)

    async def claim(
        self, project_id: str, source_id: str, busy: str, allowed: set
    ) -> Dict[str, Any]:
        """Set *busy* status unless the source is in a status outside *allowed* (409)."""
        async with _factory()() as session:
            row = await self._row(session, project_id, source_id)
            if row.status not in allowed:
                raise ConnectError(
                    f"The source is {row.status}: wait for it to finish.", status=409
                )
            row.status = busy
            row.updated_at = datetime.now(timezone.utc)
            await session.commit()
            return _detached(row)

    async def delete(self, project_id: str, source_id: str) -> Dict[str, Any]:
        async with _factory()() as session:
            row = await self._row(session, project_id, source_id)
            snapshot = _detached(row)
            await session.delete(row)
            await session.commit()
            return snapshot

    async def rotate_secrets(self, rotate: Callable[[str], str]) -> Tuple[int, List[str]]:
        """Every stored credential passed through *rotate* (encrypted again), in every
        project: ``(how many were rotated, ids of the sources none of the keys reads)``.
        One transaction: either every readable secret is rotated, or none is."""
        from ducta_server.server.db.models import ConnectionCredentialRow

        rotated, unreadable = 0, []
        async with _factory()() as session:
            rows = await session.execute(select(SourceRow).where(SourceRow.secret.is_not(None)))
            for row in rows.scalars():
                try:
                    row.secret = rotate(row.secret)
                except ConnectError:
                    unreadable.append(row.id)
                    continue
                rotated += 1
            # Connections' credentials (ADR 0003 §1): every version still kept.
            creds = await session.execute(
                select(ConnectionCredentialRow).where(
                    ConnectionCredentialRow.ciphertext.is_not(None)
                )
            )
            for cred in creds.scalars():
                try:
                    cred.ciphertext = rotate(cred.ciphertext)
                except ConnectError:
                    unreadable.append(cred.connection_id)
                    continue
                rotated += 1
            await session.commit()
        return rotated, unreadable
