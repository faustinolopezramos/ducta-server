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

Who holds which role in which project (ADR 0004 A). Without any membership, everything
works as before: global roles apply to every project.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy import delete, select

from ducta_server.server.db.models import ProjectMemberRow, UserRow
from ducta_server.server.db.session import get_session_factory
from ducta_server.server.models.auth import ROLE_PERMISSIONS


class MemberError(ValueError):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


#: Roles a project can grant: every built-in role but admin (admin is global only).
PROJECT_ROLES = tuple(r for r in ROLE_PERMISSIONS if r not in ("admin", "member"))


def _factory() -> Any:
    factory = get_session_factory()
    if factory is None:
        raise MemberError("Project roles need the server's database.", status=503)
    return factory


class MemberStore:
    async def roles_of(self, user_id: str) -> Dict[str, List[str]]:
        async with _factory()() as session:
            rows = (
                await session.execute(
                    select(ProjectMemberRow).where(ProjectMemberRow.user_id == user_id)
                )
            ).scalars()
            out: Dict[str, List[str]] = {}
            for r in rows:
                out.setdefault(r.project_id, []).append(r.role)
            return out

    async def members(self, project_id: str) -> List[Dict[str, Any]]:
        async with _factory()() as session:
            rows = (
                await session.execute(
                    select(ProjectMemberRow, UserRow.username)
                    .join(UserRow, UserRow.id == ProjectMemberRow.user_id)
                    .where(ProjectMemberRow.project_id == project_id)
                    .order_by(UserRow.username)
                )
            ).all()
            return [
                {"username": name, "role": row.role, "granted_by": row.granted_by,
                 "created_at": row.created_at.isoformat() if row.created_at else None}
                for row, name in rows
            ]  # fmt: skip

    async def _user_id(self, session: Any, username: str) -> str:
        user_id = (
            await session.execute(select(UserRow.id).where(UserRow.username == username))
        ).scalar_one_or_none()
        if user_id is None:
            raise MemberError(f"No user '{username}'.", status=404)
        return str(user_id)

    async def grant(
        self, project_id: str, username: str, role: str, granted_by: Optional[str]
    ) -> Dict[str, Any]:
        if role not in PROJECT_ROLES:
            raise MemberError(f"A project grants one of: {', '.join(PROJECT_ROLES)}.")
        async with _factory()() as session:
            user_id = await self._user_id(session, username)
            row = await session.get(ProjectMemberRow, (user_id, project_id))
            if row is None:
                session.add(ProjectMemberRow(user_id=user_id, project_id=project_id, role=role,
                                             granted_by=granted_by))  # fmt: skip
            else:
                row.role, row.granted_by = role, granted_by
            await session.commit()
        return {"username": username, "project_id": project_id, "role": role}

    async def revoke(self, project_id: str, username: str) -> bool:
        async with _factory()() as session:
            user_id = await self._user_id(session, username)
            result = await session.execute(
                delete(ProjectMemberRow).where(
                    ProjectMemberRow.user_id == user_id, ProjectMemberRow.project_id == project_id
                )
            )
            await session.commit()
            return bool(result.rowcount)
