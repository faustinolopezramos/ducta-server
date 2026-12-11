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

Connections (ADR 0003 §1–§5): personal or organization records of how to reach a
system, their versioned credentials, who may browse, use or manage them, and the log of
every read through them. A project uses a connection only through a source that binds it
(:mod:`ducta_server.server.db.stores.source_store`), within that binding's scope.

Five layers decide a read: the connection is visible to the person (or bound to the
project), the binding is active, the object is in scope, the person's role in the project
allows the action, and the system's own grants allow the credential.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select

from ducta_server.connect.errors import ConnectError
from ducta_server.server.db.models import (
    ConnectionCredentialRow,
    ConnectionGrantRow,
    ConnectionRow,
    SourceAccessRow,
    SourceRow,
)
from ducta_server.server.db.stores.source_store import _factory, _utc

LEVELS = {"browse": 1, "use": 2, "manage": 3}
SCOPES = ("personal", "organization")
MODES = ("shared", "per_user")


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")[:48]
    return slug or "connection"


def _out(row: ConnectionRow) -> Dict[str, Any]:
    return {
        "id": row.id, "slug": row.slug, "name": row.name, "scope": row.scope,
        "owner_id": row.owner_id, "owner": row.owner_name, "kind": row.kind,
        "config": json.loads(row.config or "{}"), "credential_mode": row.credential_mode,
        "status": row.status, "last_test": json.loads(row.last_test or "{}"),
        "created_at": _utc(row.created_at), "updated_at": _utc(row.updated_at),
    }  # fmt: skip


def _is_admin(user: Any) -> bool:
    return "*" in set(getattr(user, "permissions", []) or [])


class ConnectionStore:
    async def _row(self, session: Any, connection_id: str) -> ConnectionRow:
        row: Optional[ConnectionRow] = await session.get(ConnectionRow, connection_id)
        if row is None:
            raise ConnectError("No such connection.", status=404)
        return row

    async def level(self, session: Any, row: ConnectionRow, user: Any) -> int:
        """What *user* may do with the connection: 0 none, browse, use, manage."""
        if _is_admin(user) or row.owner_id == getattr(user, "id", None):
            return LEVELS["manage"]
        if row.scope == "personal":
            return 0
        if user.has_permission("connection.manage"):
            return LEVELS["manage"]
        grant = await session.get(ConnectionGrantRow, (row.id, user.id))
        return LEVELS.get(grant.permission, 0) if grant else 0

    async def get(self, connection_id: str) -> Dict[str, Any]:
        """The connection, without checking who asks (a project's binding already did)."""
        async with _factory()() as session:
            return _out(await self._row(session, connection_id))

    async def require(self, connection_id: str, user: Any, needed: str) -> Dict[str, Any]:
        async with _factory()() as session:
            row = await self._row(session, connection_id)
            have = await self.level(session, row, user)
            if have < LEVELS[needed]:
                # Not even visible: the same answer as one that does not exist.
                raise (
                    ConnectError("No such connection.", status=404)
                    if have == 0
                    else ConnectError(
                        f"Doing this with the connection takes '{needed}' on it.", status=403
                    )
                )
            return {**_out(row), "access": next(k for k, v in LEVELS.items() if v == have)}

    async def create(self, *, name: str, kind: str, scope: str, owner: Any, config: Dict[str, Any],
                     credential_mode: str = "shared", last_test: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:  # fmt: skip
        if scope not in SCOPES:
            raise ConnectError(f"A connection is {' or '.join(SCOPES)}.")
        if credential_mode not in MODES:
            raise ConnectError(f"Credentials are {' or '.join(MODES)}.")
        if scope == "organization" and not owner.has_permission("connection.manage"):
            raise ConnectError(
                "Organization connections take the connection.manage permission.", status=403
            )
        row = ConnectionRow(id=uuid.uuid4().hex, slug=_slug(name), name=name.strip(), scope=scope,
                            owner_id=owner.id, owner_name=owner.username, kind=kind,
                            config=json.dumps(config, default=str), credential_mode=credential_mode,
                            last_test=json.dumps(last_test or {}, default=str))  # fmt: skip
        async with _factory()() as session:
            taken = (await session.execute(select(ConnectionRow.slug).where(
                ConnectionRow.scope == scope, ConnectionRow.owner_id == (owner.id if scope == "personal" else ConnectionRow.owner_id)
            ))).scalars().all()  # fmt: skip
            base, k = row.slug, 2
            while row.slug in taken:
                row.slug, k = f"{base}-{k}", k + 1
            session.add(row)
            await session.commit()
            return _out(row)

    async def visible(self, user: Any) -> List[Dict[str, Any]]:
        async with _factory()() as session:
            rows = (
                (await session.execute(select(ConnectionRow).order_by(ConnectionRow.name)))
                .scalars()
                .all()
            )
            out = []
            for row in rows:
                have = await self.level(session, row, user)
                if have:
                    out.append(
                        {**_out(row), "access": next(k for k, v in LEVELS.items() if v == have)}
                    )
            return out

    async def update(self, connection_id: str, **fields: Any) -> Dict[str, Any]:
        async with _factory()() as session:
            row = await self._row(session, connection_id)
            for name, value in fields.items():
                if name in ("config", "last_test"):
                    value = json.dumps(value, default=str)
                setattr(row, name, value)
            row.updated_at = datetime.now(timezone.utc)
            await session.commit()
            return _out(row)

    async def bindings(self, connection_id: str) -> List[Dict[str, Any]]:
        async with _factory()() as session:
            rows = (
                await session.execute(
                    select(SourceRow).where(SourceRow.connection_id == connection_id)
                )
            ).scalars()
            return [
                {"project_id": r.project_id, "source_id": r.id, "alias": r.slug, "status": r.status}
                for r in rows
            ]

    # ── credentials ─────────────────────────────────────────────────────

    async def add_credential(
        self, connection_id: str, ciphertext: Optional[str], user_id: Optional[str] = None
    ) -> int:
        """A new active version (the previous one is kept, for rollback)."""
        async with _factory()() as session:
            await self._row(session, connection_id)
            q = select(ConnectionCredentialRow).where(
                ConnectionCredentialRow.connection_id == connection_id,
                ConnectionCredentialRow.user_id.is_(None) if user_id is None else ConnectionCredentialRow.user_id == user_id,
            )  # fmt: skip
            current = (await session.execute(q)).scalars().all()
            version = max((c.version for c in current), default=0) + 1
            for c in current:
                if c.status == "active":
                    c.status = "previous"
            session.add(ConnectionCredentialRow(id=uuid.uuid4().hex, connection_id=connection_id,
                                                user_id=user_id, version=version, ciphertext=ciphertext))  # fmt: skip
            await session.commit()
            return version

    async def credential(self, connection_id: str, user_id: Optional[str] = None) -> Optional[str]:
        """The active credential (a person's own one for a per-user connection)."""
        async with _factory()() as session:
            row = await self._row(session, connection_id)
            who = user_id if row.credential_mode == "per_user" else None
            if row.credential_mode == "per_user" and who is None:
                return None
            q = select(ConnectionCredentialRow.ciphertext).where(
                ConnectionCredentialRow.connection_id == connection_id,
                ConnectionCredentialRow.status == "active",
                ConnectionCredentialRow.user_id.is_(None) if who is None else ConnectionCredentialRow.user_id == who,
            )  # fmt: skip
            found: Optional[str] = (await session.execute(q)).scalar_one_or_none()
            return found

    async def versions(self, connection_id: str) -> List[Dict[str, Any]]:
        async with _factory()() as session:
            rows = (await session.execute(select(ConnectionCredentialRow).where(
                ConnectionCredentialRow.connection_id == connection_id
            ).order_by(ConnectionCredentialRow.version))).scalars()  # fmt: skip
            return [{"version": r.version, "status": r.status, "user_id": r.user_id,
                     "created_at": _utc(r.created_at)} for r in rows]  # fmt: skip

    async def destroy_previous(self, connection_id: str) -> int:
        """Destroy the kept previous versions (after the rollback window)."""
        async with _factory()() as session:
            rows = (await session.execute(select(ConnectionCredentialRow).where(
                ConnectionCredentialRow.connection_id == connection_id,
                ConnectionCredentialRow.status == "previous",
            ))).scalars().all()  # fmt: skip
            for r in rows:
                r.status, r.ciphertext = "destroyed", None
            await session.commit()
            return len(rows)

    # ── grants ──────────────────────────────────────────────────────────

    async def grants(self, connection_id: str) -> List[Dict[str, Any]]:
        from ducta_server.server.db.models import UserRow

        async with _factory()() as session:
            rows = (await session.execute(
                select(ConnectionGrantRow, UserRow.username).join(UserRow, UserRow.id == ConnectionGrantRow.user_id)
                .where(ConnectionGrantRow.connection_id == connection_id)
            )).all()  # fmt: skip
            return [
                {"username": n, "permission": g.permission, "granted_by": g.granted_by}
                for g, n in rows
            ]

    async def grant(
        self, connection_id: str, username: str, permission: str, by: str
    ) -> Dict[str, Any]:
        from ducta_server.server.db.models import UserRow

        if permission not in LEVELS:
            raise ConnectError(f"Grant one of: {', '.join(LEVELS)}.")
        async with _factory()() as session:
            row = await self._row(session, connection_id)
            if row.scope == "personal":
                raise ConnectError(
                    "A personal connection is not shared: make it an organization one first.",
                    status=409,
                )
            user_id = (
                await session.execute(select(UserRow.id).where(UserRow.username == username))
            ).scalar_one_or_none()
            if user_id is None:
                raise ConnectError(f"No user '{username}'.", status=404)
            grant = await session.get(ConnectionGrantRow, (connection_id, user_id))
            if grant is None:
                session.add(
                    ConnectionGrantRow(
                        connection_id=connection_id,
                        user_id=user_id,
                        permission=permission,
                        granted_by=by,
                    )
                )
            else:
                grant.permission, grant.granted_by = permission, by
            await session.commit()
            return {"username": username, "permission": permission}

    async def revoke_grant(self, connection_id: str, username: str) -> bool:
        from ducta_server.server.db.models import UserRow

        async with _factory()() as session:
            user_id = (
                await session.execute(select(UserRow.id).where(UserRow.username == username))
            ).scalar_one_or_none()
            grant = (
                await session.get(ConnectionGrantRow, (connection_id, user_id)) if user_id else None
            )
            if grant is None:
                return False
            await session.delete(grant)
            await session.commit()
            return True

    # ── access log ──────────────────────────────────────────────────────

    async def log(self, *, project_id: str, source_id: Optional[str], connection_id: Optional[str], user: Any,
                  action: str, ref: Optional[str] = None, outcome: str = "ok") -> None:  # fmt: skip
        async with _factory()() as session:
            session.add(SourceAccessRow(id=uuid.uuid4().hex, project_id=project_id, source_id=source_id,
                                        connection_id=connection_id, user_id=getattr(user, "id", None),
                                        username=getattr(user, "username", None), action=action, ref=ref,
                                        outcome=outcome))  # fmt: skip
            await session.commit()

    async def access_log(self, project_id: str, limit: int = 200) -> List[Dict[str, Any]]:
        async with _factory()() as session:
            rows = (await session.execute(select(SourceAccessRow).where(SourceAccessRow.project_id == project_id)
                                          .order_by(SourceAccessRow.created_at.desc()).limit(limit))).scalars()  # fmt: skip
            return [{"username": r.username, "action": r.action, "ref": r.ref, "outcome": r.outcome,
                     "source_id": r.source_id, "at": _utc(r.created_at)} for r in rows]  # fmt: skip

    async def count(self) -> int:
        async with _factory()() as session:
            return int(
                (
                    await session.execute(select(func.count()).select_from(ConnectionRow))
                ).scalar_one()
            )
