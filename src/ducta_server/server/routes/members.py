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

A project's members (ADR 0004 A): reading them needs ``project.read`` in the project;
granting and revoking needs ``members.manage`` (admins).
"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ducta_server.server.db.stores.member_store import PROJECT_ROLES, MemberError, MemberStore
from ducta_server.server.dependencies import CurrentUserDep, WorkspaceManagerDep, require_permission

router = APIRouter(prefix="/projects", tags=["Members"])
_store = MemberStore()


class RoleIn(BaseModel):
    role: str = Field(min_length=1, max_length=40)


def _http(e: MemberError) -> HTTPException:
    return HTTPException(status_code=e.status, detail=e.message)


@router.get("/{project_id}/members", dependencies=[Depends(require_permission("project.read"))],
            summary="Who holds a role in this project")  # fmt: skip
async def list_members(project_id: str, manager: WorkspaceManagerDep) -> Dict[str, Any]:
    manager.require_project(project_id)
    try:
        return {"members": await _store.members(project_id), "roles": list(PROJECT_ROLES)}
    except MemberError as e:
        raise _http(e) from e


@router.put("/{project_id}/members/{username}", dependencies=[Depends(require_permission("members.manage"))],
            summary="Give a person a role in this project")  # fmt: skip
async def grant_member(project_id: str, username: str, body: RoleIn, manager: WorkspaceManagerDep,
                       user: CurrentUserDep) -> Dict[str, Any]:  # fmt: skip
    manager.require_project(project_id)
    try:
        return await _store.grant(project_id, username, body.role, user.username)
    except MemberError as e:
        raise _http(e) from e


@router.delete("/{project_id}/members/{username}", status_code=204,
               dependencies=[Depends(require_permission("members.manage"))],
               summary="Take a person's role in this project away")  # fmt: skip
async def revoke_member(project_id: str, username: str, manager: WorkspaceManagerDep) -> None:
    manager.require_project(project_id)
    try:
        if not await _store.revoke(project_id, username):
            raise HTTPException(status_code=404, detail=f"{username} holds no role here")
    except MemberError as e:
        raise _http(e) from e
