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

Starting a pipeline's run, or a sweep of runs, from the project.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List, Optional

from fastapi import APIRouter, Depends

from ducta_server.engine.edit import NodeNotFoundError, ValidationError
from ducta_server.server.dependencies import (
    CurrentUserDep,
    ExecutionManagerDep,
    WorkspaceManagerDep,
    require_permission,
)
from ducta_server.server.exceptions import http_error_on
from ducta_server.server.execution.runner import RunSpec
from ducta_server.server.models.execution import (
    ExecuteRequest,
    ExecutionResponse,
    ExecutionStatus,
    SweepRequest,
    SweepResponse,
)
from ducta_server.server.models.spec import pipeline_node_names
from ducta_server.server.routes._project_deps import (
    ProjectServiceDep,
)
from ducta_server.server.routes.projects.tools import _check_debug_allowed
from ducta_server.server.services.project import ProjectService
from ducta_server.server.workspace.manager import WorkspaceManager

router = APIRouter(prefix="/projects", tags=["Projects"])


def _prepare_run(
    project_id: str,
    name: str,
    node_name: Optional[str],
    svc: ProjectService,
    manager: WorkspaceManager,
) -> Path:
    """Checks shared by execute and sweep; returns the directory to run from."""
    from ducta import ProjectConfigError, validate_project

    spec = svc.get_pipeline(project_id, name)
    if node_name is not None and node_name not in pipeline_node_names(spec):
        raise NodeNotFoundError(f"Node '{node_name}' not found in pipeline '{name}'")
    root = manager.for_project(project_id).root
    # The project as Ducta loads it (its graph and cycles included); the run's own
    # preflight checks the rest.
    try:
        validate_project(root)
    except ProjectConfigError as e:
        raise ValidationError(
            f"Pipeline '{name}' cannot run: the project does not load",
            detail={"errors": [{"error": problem} for problem in e.problems]},
        ) from e
    return root


@router.post(
    "/{project_id}/pipelines/{name}/execute",
    response_model=ExecutionResponse,
    status_code=202,
    dependencies=[Depends(require_permission("pipeline.execute"))],
)
async def execute_project_pipeline(
    project_id: str,
    name: str,
    body: ExecuteRequest,
    exec_manager: ExecutionManagerDep,
    manager: WorkspaceManagerDep,
    svc: ProjectServiceDep,
    current_user: CurrentUserDep,
) -> ExecutionResponse:
    exec_source = _prepare_run(project_id, name, body.node_name, svc, manager)

    # validate_only: return a synthetic completed record without running
    if body.validate_only:
        now = datetime.now(timezone.utc)
        return ExecutionResponse(
            id=str(uuid.uuid4()),
            pipeline_name=name,
            project_id=project_id,
            env=body.env,
            status=ExecutionStatus.SUCCESS,
            dry_run=False,
            started_at=now,
            finished_at=now,
            exit_code=0,
            duration_seconds=0.0,
        )

    from ducta_server.server.services.governance import check_can_run

    check_can_run(current_user, body.env, svc.store(project_id).root)
    if body.debug:
        _check_debug_allowed()
    node_names = await asyncio.to_thread(_scope_nodes, svc, manager, project_id, name, body)
    if body.sample_rows and body.node_name and not node_names:
        # A sample run of one node is that node alone, reading its inputs as
        # materialized — never a re-run of the pipelines upstream of it.
        node_names = [body.node_name]
    return exec_manager.execute(
        RunSpec(
            source_path=exec_source,
            pipeline_name=name,
            env=body.env,
            node_name=body.node_name,
            node_names=node_names,
            sample_rows=body.sample_rows,
            debug=body.debug,
            pause_after=body.pause_after,
            dry_run=body.dry_run,
            start_date=body.start_date,
            end_date=body.end_date,
            project_id=project_id,
            started_by=current_user.id,
            model_version=body.model_version,
            hyperparams=body.hyperparams,
            sanity_only=body.sanity_only,
            reuse_upstream=body.reuse_upstream,
            rerun_all=body.rerun_all,
        )
    )


def _scope_nodes(
    svc: ProjectService, manager: Any, project_id: str, name: str, body: ExecuteRequest
) -> Optional[List[str]]:
    """The nodes a scoped run covers; None for the whole pipeline (or one `node_name`)."""
    from ducta_server.server.services.run_scope import resolve_scope

    if not body.scope and not body.nodes:
        return None
    store = svc.store(project_id)
    members = list((store.pipelines().get(name) or {}).get("nodes") or [])
    not_fresh = None
    if body.scope == "stale":
        from ducta_server.engine.audit import latest_successful, node_freshness

        last_ok = latest_successful(manager.for_project(project_id).root, body.env)
        not_fresh = [n for n, f in node_freshness(store, last_ok).items() if f.state != "fresh"]
    with http_error_on(400):
        return resolve_scope(body.scope, body.nodes, members, store.nodes(), not_fresh)


@router.post(
    "/{project_id}/pipelines/{name}/sweep",
    response_model=SweepResponse,
    status_code=202,
    dependencies=[Depends(require_permission("pipeline.execute"))],
    summary="Launch a hyperparameter sweep (one execution per combination)",
)
async def sweep_project_pipeline(
    project_id: str,
    name: str,
    body: SweepRequest,
    exec_manager: ExecutionManagerDep,
    manager: WorkspaceManagerDep,
    svc: ProjectServiceDep,
    current_user: CurrentUserDep,
) -> SweepResponse:
    from ducta_server.server.services.governance import check_can_run

    check_can_run(current_user, body.env, svc.store(project_id).root)
    exec_source = _prepare_run(project_id, name, body.node_name, svc, manager)
    with http_error_on(422, ValueError, KeyError):
        return exec_manager.execute_sweep(
            source_path=exec_source,
            pipeline_name=name,
            env=body.env,
            sweep=body.sweep,
            node_name=body.node_name,
            start_date=body.start_date,
            end_date=body.end_date,
            model_version=body.model_version,
            base_hyperparams=body.base_hyperparams,
            project_id=project_id,
            user_id=current_user.id,
        )
