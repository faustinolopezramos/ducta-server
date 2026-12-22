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

The schemas of a pipeline's nodes: all of them, or one.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends

from ducta_server.server.dependencies import (
    ExecutionManagerDep,
    NodeServiceDep,
    require_permission,
)
from ducta_server.server.exceptions import http_error_on
from ducta_server.server.models.node_schema import (
    PipelineNodeSchemaResponse,
    PipelineNodesSchemaResponse,
)
from ducta_server.server.routes._project_deps import (
    DatasetServiceDep,
    ProjectServiceDep,
)
from ducta_server.server.services.node_schema_service import NodeSchemaService
from ducta_server.server.utils.validators import validate_environment_name

router = APIRouter(prefix="/projects", tags=["Projects"])


@router.get(
    "/{project_id}/pipelines/{pipeline_name}/nodes/schema",
    response_model=PipelineNodesSchemaResponse,
    dependencies=[Depends(require_permission("node.read"))],
    summary="Get the enriched schema of every node in a pipeline",
)
def get_pipeline_node_schemas(
    project_id: str,
    pipeline_name: str,
    svc: ProjectServiceDep,
    node_svc: NodeServiceDep,
    exec_manager: ExecutionManagerDep,
    dataset_svc: DatasetServiceDep,
    env: Optional[str] = None,
) -> PipelineNodesSchemaResponse:
    """
    Same detail as the per-node schema endpoint, for all of a pipeline's nodes in
    one request, plus the pipeline's latest run.

    With *env*, each node's last run also comes from that environment's run
    certificates, so a run started from the CLI counts too.

    A plain ``def`` on purpose: it reads the pipelines file, the node specs and
    each node's source file, so FastAPI runs it in the threadpool instead of on
    the event loop.
    """
    if env:
        with http_error_on(400):
            validate_environment_name(env)
    return NodeSchemaService(svc, node_svc, exec_manager, dataset_svc).build_all(
        project_id, pipeline_name, env
    )


@router.get(
    "/{project_id}/pipelines/{pipeline_name}/nodes/{node_id}/schema",
    response_model=PipelineNodeSchemaResponse,
    dependencies=[Depends(require_permission("node.read"))],
    summary="Get enriched node schema with I/O and execution info",
)
async def get_node_schema_in_pipeline(
    project_id: str,
    pipeline_name: str,
    node_id: str,
    svc: ProjectServiceDep,
    node_svc: NodeServiceDep,
    exec_manager: ExecutionManagerDep,
    dataset_svc: DatasetServiceDep,
) -> PipelineNodeSchemaResponse:
    """
    Get enriched schema information for a node within a pipeline context.

    Includes:
    - Node metadata (type, module, function, description)
    - Input/output datasets, resolved against ``input_config`` / ``output_config``
      so each carries its real format, filepath, write mode and schema
    - File path, size, existence
    - Quality checks and gate behavior
    - Last execution status, time, and duration
    """
    return NodeSchemaService(svc, node_svc, exec_manager, dataset_svc).build(
        project_id, pipeline_name, node_id
    )
