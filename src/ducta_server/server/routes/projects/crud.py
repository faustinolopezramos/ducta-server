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

Projects: list, create, import, read, update, delete, and the project file's schema.
"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from ducta_server.server.dependencies import (
    CurrentUserDep,
    require_permission,
)
from ducta_server.server.models.project import (
    ImportProjectRequest,
    ProjectCreateRequest,
    ProjectListResponse,
    ProjectResponse,
    ProjectUpdateRequest,
)
from ducta_server.server.routes._project_deps import (
    ProjectServiceDep,
)

router = APIRouter(prefix="/projects", tags=["Projects"])


@router.get("", response_model=ProjectListResponse)
async def list_projects(
    svc: ProjectServiceDep,
    user: CurrentUserDep,
    skip: int = 0,
    limit: int = 50,
) -> ProjectListResponse:
    """The projects this person may read: every one with a global role that reads
    projects, else only those they hold a role in."""
    if user.has_permission("project.read"):
        return svc.list_projects_paginated(skip=skip, limit=limit)
    if not user.project_roles:
        raise HTTPException(status_code=403, detail="Permission 'project.read' required")
    listed = svc.list_projects_paginated(skip=0, limit=10_000)
    mine = [p for p in listed.projects if user.has_permission("project.read", p.id)]
    page = mine[skip : skip + limit]
    return ProjectListResponse(
        projects=page, count=len(page), total=len(mine), skip=skip, limit=limit
    )


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=201,
    dependencies=[Depends(require_permission("project.write"))],
)
async def create_project(body: ProjectCreateRequest, svc: ProjectServiceDep) -> ProjectResponse:
    return svc.create_project(body)


@router.post(
    "/import",
    response_model=ProjectResponse,
    dependencies=[Depends(require_permission("project.write"))],
)
async def import_project(body: ImportProjectRequest, svc: ProjectServiceDep) -> ProjectResponse:
    return svc.import_project(body)


@router.get(
    "/{project_id}",
    response_model=ProjectResponse,
    dependencies=[Depends(require_permission("project.read"))],
)
async def get_project(project_id: str, svc: ProjectServiceDep) -> ProjectResponse:
    return svc.get_project(project_id)


@router.patch(
    "/{project_id}",
    response_model=ProjectResponse,
    dependencies=[Depends(require_permission("project.write"))],
)
async def update_project(
    project_id: str, body: ProjectUpdateRequest, svc: ProjectServiceDep
) -> ProjectResponse:
    return svc.update_project(project_id, body)


@router.delete(
    "/{project_id}", status_code=204, dependencies=[Depends(require_permission("project.write"))]
)
async def delete_project(project_id: str, svc: ProjectServiceDep, force: bool = False) -> None:
    svc.delete_project(project_id, force=force)


@router.get(
    "/{project_id}/schema",
    summary="JSON Schema of the project's files",
    description=(
        "The format-2 JSON Schema (`ducta.yaml`, catalog entries, pipeline files, "
        "quality profiles) — what `.ducta/schema/*.json` holds — for editor completion "
        "and client-side validation."
    ),
    dependencies=[Depends(require_permission("project.read"))],
)
async def get_project_schema(project_id: str, svc: ProjectServiceDep) -> Dict[str, Any]:
    from ducta_server.engine.edit import json_schema
    from ducta_server.project_sections import with_section_schemas

    svc.get_project(project_id)  # 404 for an unknown project
    # Ducta's schema, with this platform's own sections (alerts, sentinel, ai) described.
    return with_section_schemas(json_schema())
