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

Dashboards and reports (Horizon 2): tiles over data products, refreshed
from certified runs, rendered as Markdown. The rules are
:mod:`ducta_server.analyst.dashboards`; this module is HTTP.
"""

from __future__ import annotations

import uuid
from typing import Any, Dict, List

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from ducta_server.analyst import dashboards
from ducta_server.server.dependencies import CurrentUserDep, WorkspaceManagerDep, require_permission
from ducta_server.server.routes import analyst as analyst_routes
from ducta_server.server.routes.data_products import errors, store
from ducta_server.server.routes.understand import _can_read_rows, _env, _root

router = APIRouter(prefix="/projects", tags=["Dashboards"])
READ = [Depends(require_permission("pipeline.read"))]
WRITE = [Depends(require_permission("pipeline.write"))]


class DashboardIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class TileIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    product_id: str = Field(min_length=1, max_length=64)
    plan: Dict[str, Any]


@router.get("/{project_id}/dashboards", dependencies=READ, summary="Dashboards")
async def list_dashboards(project_id: str, manager: WorkspaceManagerDep) -> List[Dict[str, Any]]:
    _root(manager, project_id)
    with errors():
        return await store.dashboards(project_id)


@router.post(
    "/{project_id}/dashboards", dependencies=WRITE, status_code=201, summary="A new dashboard"
)
async def create(
    project_id: str, body: DashboardIn, manager: WorkspaceManagerDep
) -> Dict[str, Any]:
    _root(manager, project_id)
    with errors():
        return await store.create_dashboard(project_id, body.name.strip())


@router.post("/{project_id}/dashboards/{dashboard_id}/tiles", dependencies=WRITE, status_code=201,
             summary="Add a tile: a plan over a data product")  # fmt: skip
async def add_tile(
    project_id: str, dashboard_id: str, body: TileIn, manager: WorkspaceManagerDep
) -> Dict[str, Any]:
    from ducta_server.analyst.plan import parse_plan

    _root(manager, project_id)
    with errors():
        await store.product(project_id, body.product_id)
        parse_plan(body.plan)
        board = await store.dashboard(project_id, dashboard_id)
        tile = {
            "id": uuid.uuid4().hex[:12],
            "title": body.title,
            "product_id": body.product_id,
            "plan": body.plan,
        }
        return await store.set_tiles(project_id, dashboard_id, [*board["tiles"], tile])


@router.delete(
    "/{project_id}/dashboards/{dashboard_id}",
    dependencies=WRITE,
    status_code=204,
    summary="Delete a dashboard",
)
async def delete(project_id: str, dashboard_id: str, manager: WorkspaceManagerDep) -> None:
    _root(manager, project_id)
    with errors():
        await store.delete_dashboard(project_id, dashboard_id)


@router.post("/{project_id}/dashboards/{dashboard_id}/refresh", dependencies=WRITE,
             summary="Refresh tiles from their products' newest certified runs")  # fmt: skip
async def refresh(
    project_id: str,
    dashboard_id: str,
    manager: WorkspaceManagerDep,
    user: CurrentUserDep,
    env: str = "dev",
) -> Dict[str, Any]:
    root, env = _root(manager, project_id), _env(env)
    _can_read_rows(user, env, root)
    with errors():
        return await dashboards.refresh(store, project_id, root, env, dashboard_id,
                                        analyst_routes.scope_for(project_id, root, env, user))  # fmt: skip


@router.get(
    "/{project_id}/dashboards/{dashboard_id}",
    dependencies=READ,
    summary="A dashboard and its certified tiles",
)
async def get(
    project_id: str,
    dashboard_id: str,
    manager: WorkspaceManagerDep,
    user: CurrentUserDep,
    env: str = "dev",
) -> Dict[str, Any]:
    root, env = _root(manager, project_id), _env(env)
    _can_read_rows(user, env, root)  # a tile is the data of its environment
    with errors():
        return await dashboards.view(store, project_id, root, env, dashboard_id)


@router.get("/{project_id}/dashboards/{dashboard_id}/report", dependencies=READ,
            response_class=PlainTextResponse, summary="The dashboard as a Markdown report, with provenance")  # fmt: skip
async def report(
    project_id: str,
    dashboard_id: str,
    manager: WorkspaceManagerDep,
    user: CurrentUserDep,
    env: str = "dev",
) -> str:
    root, env = _root(manager, project_id), _env(env)
    _can_read_rows(user, env, root)
    with errors():
        return dashboards.report(await dashboards.view(store, project_id, root, env, dashboard_id))
