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

What a project's state is: staleness, effective configuration per node, dataset previews,
the Ruff configuration, last successful runs, metrics, locations and governance.
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ducta_server.server.dependencies import (
    CurrentUserDep,
    WorkspaceManagerDep,
    require_permission,
)
from ducta_server.server.exceptions import http_error_on
from ducta_server.server.routes._project_deps import (
    ProjectServiceDep,
)
from ducta_server.server.utils.validators import validate_environment_name

router = APIRouter(prefix="/projects", tags=["Projects"])


class NodeFreshnessModel(BaseModel):
    node: str
    pipeline: Optional[str] = None
    state: str = Field(description="fresh | stale | never")
    reasons: List[str] = Field(default_factory=list)
    last_run_id: Optional[str] = None
    last_run_at: Optional[str] = None


@router.get(
    "/{project_id}/staleness",
    response_model=List[NodeFreshnessModel],
    summary="Which nodes changed since their last successful run",
    description=(
        "Per node, in `env`: stale when its function changed since its pipeline's last "
        "successful run, or when it reads from a stale node; never when no successful run "
        "included it. Computed from the source and the run certificates; nothing is imported."
    ),
    dependencies=[Depends(require_permission("execution.read"))],
)
async def get_staleness(
    project_id: str, svc: ProjectServiceDep, manager: WorkspaceManagerDep, env: str = "dev"
) -> List[NodeFreshnessModel]:
    from ducta_server.engine.audit import freshness_dicts, latest_successful, node_freshness

    with http_error_on(400):
        validate_environment_name(env)
    store = svc.store(project_id)

    def compute() -> List[Dict[str, Any]]:
        last_ok = latest_successful(manager.for_project(project_id).root, env)
        return freshness_dicts(node_freshness(store, last_ok))

    return [NodeFreshnessModel(**d) for d in await asyncio.to_thread(compute)]


class EffectiveConfigRow(BaseModel):
    key: str
    values: Dict[str, Any]
    sources: Dict[str, str] = Field(
        description="node | pipeline defaults | project defaults | framework default"
    )
    overridden: Dict[str, bool] = Field(description="Per environment: differs from base")


class EffectiveConfigResponse(BaseModel):
    environments: List[str]
    rows: List[EffectiveConfigRow]


@router.get(
    "/{project_id}/pipelines/{name}/nodes/{node}/effective-config",
    response_model=EffectiveConfigResponse,
    summary="A node's settings as they apply in each environment, and where each comes from",
    dependencies=[Depends(require_permission("pipeline.read"))],
)
async def get_node_effective_config(
    project_id: str, name: str, node: str, svc: ProjectServiceDep
) -> EffectiveConfigResponse:
    from ducta_server.engine.edit import NodeNotFoundError as _NodeNotFound
    from ducta_server.engine.edit import effective_node_config

    store = svc.store(project_id)
    try:
        result = await asyncio.to_thread(effective_node_config, store.root, name, node)
    except KeyError as e:
        raise _NodeNotFound(str(e), detail={"node": node}) from e
    return EffectiveConfigResponse.model_validate(result)


class DatasetColumn(BaseModel):
    name: str
    type: str


class DatasetPreviewResponse(BaseModel):
    dataset: str
    env: str
    available: bool
    reason: Optional[str] = Field(
        default=None, description="Why there is no preview, when there is none"
    )
    path: Optional[str] = None
    format: Optional[str] = None
    columns: List[DatasetColumn] = Field(default_factory=list)
    rows: List[Dict[str, Any]] = Field(default_factory=list)
    total_rows: Optional[int] = None
    modified_at: Optional[str] = Field(
        default=None, description="When the data was last written (local files only)"
    )


@router.get(
    "/{project_id}/datasets/{dataset}/preview",
    response_model=DatasetPreviewResponse,
    summary="The first rows and the columns of a dataset, as materialized in an environment",
    dependencies=[Depends(require_permission("execution.read"))],
)
async def preview_dataset(
    project_id: str,
    dataset: str,
    manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
    env: str = "dev",
    limit: int = Query(default=100, ge=1, le=1000),
    scratch: bool = Query(default=False, description="Read what the last sample run wrote"),
) -> DatasetPreviewResponse:
    from ducta_server.engine.audit import PreviewUnavailable, dataset_location, preview
    from ducta_server.server.services.data_access import (
        check_can_read_rows,
        hidden_columns,
        mask_rows,
    )

    with http_error_on(400):
        validate_environment_name(env)
    project_dir = manager.for_project(project_id).root
    check_can_read_rows(current_user, env, project_dir)

    def read() -> Dict[str, Any]:
        path, fmt = dataset_location(project_dir, env, dataset, scratch=scratch)
        data = preview(path, fmt, limit)
        data["rows"] = mask_rows(
            data.get("rows") or [], hidden_columns(current_user, project_dir, env, dataset)
        )
        return data

    try:
        data = await asyncio.to_thread(read)
    except KeyError as e:
        raise HTTPException(
            status_code=404, detail=f"No dataset '{dataset}' in this project"
        ) from e
    except PreviewUnavailable as e:
        return DatasetPreviewResponse(dataset=dataset, env=env, available=False, reason=str(e))
    return DatasetPreviewResponse(dataset=dataset, env=env, available=True, **data)


@router.get(
    "/{project_id}/ruff-config",
    summary="The project's Ruff settings, for linting and formatting in the editor",
    description="`[tool.ruff]` from pyproject.toml, or ruff.toml / .ruff.toml, as JSON; {} if none.",
    dependencies=[Depends(require_permission("project.read"))],
)
async def get_ruff_config(project_id: str, svc: ProjectServiceDep) -> Dict[str, Any]:
    import tomllib

    root = svc.store(project_id).root
    for candidate in (root / "ruff.toml", root / ".ruff.toml"):
        if candidate.is_file():
            with http_error_on(400):
                return tomllib.loads(candidate.read_text(encoding="utf-8"))
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        with http_error_on(400):
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        ruff = (data.get("tool") or {}).get("ruff")
        return ruff if isinstance(ruff, dict) else {}
    return {}


class LastSuccessResponse(BaseModel):
    pipeline: str
    env: str
    run_id: Optional[str] = None
    started_at: Optional[str] = None
    git_commit: Optional[str] = Field(
        default=None, description="The commit the run's code was at, when it ran inside git"
    )
    git_dirty: Optional[bool] = Field(default=None, description="It ran uncommitted changes")


@router.get(
    "/{project_id}/pipelines/{name}/last-success",
    response_model=LastSuccessResponse,
    summary="A pipeline's last successful run in an environment, and the commit it ran",
    dependencies=[Depends(require_permission("execution.read"))],
)
async def get_last_success(
    project_id: str, name: str, manager: WorkspaceManagerDep, env: str = "dev"
) -> LastSuccessResponse:
    from ducta_server.engine.audit import latest_successful

    with http_error_on(400):
        validate_environment_name(env)
    found = await asyncio.to_thread(latest_successful, manager.for_project(project_id).root, env)
    cert = found.get(name)
    if cert is None:
        return LastSuccessResponse(pipeline=name, env=env)
    environment = cert.get("environment") or {}
    return LastSuccessResponse(
        pipeline=name,
        env=env,
        run_id=cert.get("run_id"),
        started_at=cert.get("started_at"),
        git_commit=environment.get("git_commit"),
        git_dirty=environment.get("git_dirty"),
    )


@router.get(
    "/{project_id}/metrics",
    summary="Runs, success rate, durations and SLA freshness, per pipeline and node",
    description=(
        "Read from the run certificates of `env` over the last `days` days: per pipeline its "
        "runs, success rate, p50/p95 duration, recent trend and whether its last success meets "
        "`metadata.sla`; per node its durations and failures."
    ),
    dependencies=[Depends(require_permission("execution.read"))],
)
async def get_project_metrics(
    project_id: str,
    svc: ProjectServiceDep,
    manager: WorkspaceManagerDep,
    env: str = "dev",
    days: int = Query(default=30, ge=1, le=365),
) -> Dict[str, Any]:
    from ducta_server.engine.audit import certificates
    from ducta_server.runs.metrics import project_metrics

    with http_error_on(400):
        validate_environment_name(env)
    store = svc.store(project_id)

    def compute() -> Dict[str, Any]:
        slas: Dict[str, Optional[str]] = {}
        try:
            for name, pipeline in store.project().pipelines.items():
                sla = (pipeline.metadata or {}).get("sla")
                slas[name] = str(sla) if sla else None
        except Exception:  # noqa: BLE001 — a project that does not load still has its history
            pass
        root = manager.for_project(project_id).root
        certs = [data for _env, data in certificates(root, env)]
        return project_metrics(certs, slas, days=days)

    return await asyncio.to_thread(compute)


def _split_location(loc: str) -> Dict[str, Any]:
    file, _, line = loc.rpartition(":")
    return {"file": file, "line": int(line)} if line.isdigit() else {"file": loc, "line": None}


@router.get(
    "/{project_id}/locations",
    summary="Where each dataset, pipeline and node is written (file:line)",
    description="For go-to-definition in the editor: a dataset to its catalog entry, a node to "
    "its block in the pipeline file. Read without loading the project's code.",
    dependencies=[Depends(require_permission("project.read"))],
)
async def get_locations(project_id: str, svc: ProjectServiceDep) -> Dict[str, Any]:
    from ducta import read_project

    root = svc.store(project_id).root

    def read() -> Dict[str, Any]:
        located = read_project(root, expand=False)
        datasets: Dict[str, Any] = {}
        nodes: Dict[str, Any] = {}
        pipelines: Dict[str, Any] = {}
        for key, loc in located.where.items():
            if len(key) == 2 and key[0] == "catalog":
                datasets[key[1]] = _split_location(loc)
            elif len(key) == 4 and key[0] == "pipelines" and key[2] == "nodes":
                nodes[key[3]] = {**_split_location(loc), "pipeline": key[1]}
        for name, path in located.pipeline_files.items():
            pipelines[name] = {"file": path.relative_to(root).as_posix(), "line": 1}
        return {"datasets": datasets, "nodes": nodes, "pipelines": pipelines}

    with http_error_on(400, Exception):
        return await asyncio.to_thread(read)


@router.get(
    "/{project_id}/governance",
    summary="Protected environments, and whether the current user may run in them",
    dependencies=[Depends(require_permission("project.read"))],
)
async def get_governance(
    project_id: str, svc: ProjectServiceDep, current_user: CurrentUserDep
) -> Dict[str, Any]:
    from ducta_server.engine.edit import protected_environments
    from ducta_server.server.models.auth import PROTECTED_PERMISSION

    protected = await asyncio.to_thread(protected_environments, svc.store(project_id).root)
    return {
        "protected_environments": protected,
        "can_run_protected": current_user.has_permission(PROTECTED_PERMISSION),
        "permission": PROTECTED_PERMISSION,
    }
