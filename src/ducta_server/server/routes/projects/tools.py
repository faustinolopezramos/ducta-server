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

Working on a project: the debugger, edits as operations, comparing environments and
the code index.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ducta_server.server.config import get_settings
from ducta_server.server.dependencies import (
    WorkspaceManagerDep,
    require_permission,
)
from ducta_server.server.routes._project_deps import (
    ProjectServiceDep,
)

router = APIRouter(prefix="/projects", tags=["Projects"])


def _check_debug_allowed() -> None:
    from ducta_server.server.services import debugger

    if get_settings().auth_enabled and not get_settings().debug:
        # A shared server: a debugger can read and change anything in the process.
        raise HTTPException(
            status_code=403,
            detail="Debug runs are for a local server (auth off, or DEBUG=true)",
        )
    if not debugger.available():
        raise HTTPException(
            status_code=409,
            detail="debugpy is not installed where the API runs: pip install debugpy",
        )


@router.get(
    "/{project_id}/debugger",
    summary="Whether a run can be debugged, and how to attach an IDE",
    dependencies=[Depends(require_permission("pipeline.execute"))],
)
async def get_debugger(project_id: str, manager: WorkspaceManagerDep) -> Dict[str, Any]:
    from ducta_server.server.services import debugger

    root = manager.for_project(project_id).root
    port = debugger.DEFAULT_PORT  # each debug run has its own; this is the IDE example's
    allowed = not (get_settings().auth_enabled and not get_settings().debug)
    return {
        "available": debugger.available() and allowed,
        "reason": None
        if debugger.available() and allowed
        else ("Debug runs are for a local server" if not allowed else "pip install debugpy"),
        "host": debugger.HOST,
        "port": port,
        "root": str(root.resolve()),
        "vscode": debugger.attach_config(root, port),
    }


class PipelineOpsRequest(BaseModel):
    ops: List[Dict[str, Any]] = Field(
        min_length=1,
        max_length=200,
        description="connect | disconnect | add_output | remove_output | add_node | "
        "remove_node | set — applied in order, all or none",
    )
    expected_version: Optional[str] = Field(
        default=None, description="The pipelines' version this edit was made against (OCC)"
    )
    new_datasets: Dict[str, Dict[str, Any]] = Field(
        default_factory=dict,
        description="Datasets the edit introduces: name → catalog entry. Added to the catalog "
        "file their layer belongs in; existing names are left alone.",
    )


class PipelineOpsResponse(BaseModel):
    version: str = Field(description="The pipelines' new version — the next expected_version")
    inverse: List[Dict[str, Any]] = Field(description="Operations that undo this edit, in order")


@router.post(
    "/{project_id}/pipelines/{name}/ops",
    response_model=PipelineOpsResponse,
    summary="Edit a pipeline the way the canvas does",
    description=(
        "Small edits to the pipeline's file — connect a dataset to a node, add or remove a "
        "node, set one of its keys — applied to the YAML in place (comments and order kept), "
        "validated with the whole project, not committed. The response carries the inverse "
        "operations, which undo it."
    ),
    dependencies=[Depends(require_permission("pipeline.write"))],
)
async def apply_pipeline_ops(
    project_id: str, name: str, body: PipelineOpsRequest, svc: ProjectServiceDep
) -> PipelineOpsResponse:
    store = svc.store(project_id)
    version, inverse = await asyncio.to_thread(
        store.apply_pipeline_ops, name, body.ops, body.expected_version, body.new_datasets
    )
    return PipelineOpsResponse(version=version, inverse=inverse)


class EnvironmentRow(BaseModel):
    key: str = Field(description="Dotted path, e.g. settings.max_parallel_nodes")
    values: Dict[str, Any] = Field(description="Effective value per environment ('base' first)")
    differs: bool = Field(description="Some environment changes it")
    overridden: Dict[str, bool] = Field(description="Per environment: differs from base")


class EnvironmentsCompareResponse(BaseModel):
    environments: List[str]
    rows: List[EnvironmentRow]


@router.get(
    "/{project_id}/environments/compare",
    response_model=EnvironmentsCompareResponse,
    summary="Effective configuration per environment, side by side",
    description=(
        "Every `paths` and `settings` value in force in each environment, plus the catalog "
        "and pipeline values an environment changes."
    ),
    dependencies=[Depends(require_permission("project.read"))],
)
async def compare_project_environments(
    project_id: str, svc: ProjectServiceDep
) -> EnvironmentsCompareResponse:
    from ducta_server.engine.edit import compare_environments

    svc.get_project(project_id)
    result = await asyncio.to_thread(compare_environments, svc.store(project_id).root)
    return EnvironmentsCompareResponse.model_validate(result)


class CodeFunction(BaseModel):
    name: str
    line: int
    params: List[str] = Field(default_factory=list)
    docstring: Optional[str] = None


class CodeIndexNode(BaseModel):
    node: str
    pipeline: Optional[str] = None
    module: str
    function: str
    file: str = Field(description="Relative to the project root")
    workspace_file: str = Field(description="Relative to the workspace root (/workspace/files)")
    line: Optional[int] = Field(default=None, description="Line of `def function`; null if absent")
    exists: bool
    params: List[str] = Field(default_factory=list)
    inputs: Dict[str, str] = Field(default_factory=dict)


class CodeIndexResponse(BaseModel):
    root: str = Field(
        default="", description="The project's folder, relative to the workspace ('' at its root)"
    )
    nodes: List[CodeIndexNode]
    files: Dict[str, List[CodeFunction]] = Field(
        description="Top-level functions of every file a node runs, by project-relative path"
    )


@router.get(
    "/{project_id}/code-index",
    response_model=CodeIndexResponse,
    summary="Which function each node runs, and where",
    description=(
        "For every node that runs project code: its module, function, file and the line of "
        "its `def`; and every top-level function of those files. Read from the syntax tree — "
        "no project module is imported."
    ),
    dependencies=[Depends(require_permission("node.read"))],
)
async def get_code_index(project_id: str, svc: ProjectServiceDep) -> CodeIndexResponse:
    from ducta_server.engine.edit import build_code_index

    svc.get_project(project_id)
    store = svc.store(project_id)
    index = await asyncio.to_thread(build_code_index, store, svc.workspace_path)
    try:
        root = Path(store.root).resolve().relative_to(Path(svc.workspace_path).resolve()).as_posix()
    except ValueError:
        root = ""
    return CodeIndexResponse.model_validate({**index, "root": "" if root == "." else root})
