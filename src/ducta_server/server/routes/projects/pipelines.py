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

A project's pipelines and datasets: list, create, read, update, delete, their YAML source,
dependencies between pipelines, and validating unsaved edits.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from ducta_server.server.dependencies import (
    NodeServiceDep,
    require_permission,
)
from ducta_server.server.exceptions import http_error_on
from ducta_server.server.models.dataset import DatasetListResponse
from ducta_server.server.models.problems import ProblemModel
from ducta_server.server.models.spec import PipelineSpec, validate_pipeline
from ducta_server.server.routes._project_deps import (
    DatasetServiceDep,
    ProjectServiceDep,
)
from ducta_server.server.services.dependency_graph import (
    DependencyEdge,
    build_dependency_graph,
    pipeline_depends_on,
)
from ducta_server.server.services.project import ProjectService
from ducta_server.server.utils.validators import validate_identifier

router = APIRouter(prefix="/projects", tags=["Projects"])


class ProjectPipelineResponse(BaseModel):
    name: str
    spec: PipelineSpec = Field(
        description="Pipeline specification. Documented fields mirror the runtime "
        "schema; unknown keys are preserved verbatim so the YAML round-trip is lossless."
    )
    project_id: str
    commit_sha: Optional[str] = Field(
        default=None,
        description="Version token of the project's pipelines/ directory right after "
        "this write (a content hash; saving does not commit) — pass it back as "
        "`expected_sha` on the next update/delete to detect a concurrent edit "
        "instead of silently overwriting it.",
    )


class ProjectPipelinesListResponse(BaseModel):
    project_id: str
    pipelines: Dict[str, PipelineSpec] = Field(description="Pipeline name → specification")
    count: int
    commit_sha: Optional[str] = Field(
        default=None,
        description="Version token (content hash) of this project's pipelines/ "
        "directory as a whole, so OCC is project-scoped, not per-pipeline. Pass "
        "back as `expected_sha` on update/delete.",
    )


class ProjectPipelineCreateRequest(BaseModel):
    name: str = Field(description="Pipeline identifier")
    spec: Dict[str, Any] = Field(description="Pipeline specification")


class ProjectPipelineUpdateRequest(BaseModel):
    spec: Dict[str, Any] = Field(description="Pipeline specification")
    expected_sha: Optional[str] = Field(
        default=None,
        description="Version token the caller last saw (from a previous "
        "ProjectPipelineResponse.commit_sha). If the pipelines changed since, "
        "the update is rejected with 409 instead of overwriting it.",
    )


@router.get(
    "/{project_id}/pipelines",
    response_model=ProjectPipelinesListResponse,
    dependencies=[Depends(require_permission("pipeline.read"))],
)
async def list_project_pipelines(
    project_id: str, svc: ProjectServiceDep
) -> ProjectPipelinesListResponse:
    pipelines = svc.list_project_pipelines(project_id)
    return ProjectPipelinesListResponse(
        project_id=project_id,
        pipelines=pipelines,
        count=len(pipelines),
        commit_sha=svc.get_pipelines_commit_sha(project_id),
    )


class ProjectDependenciesResponse(BaseModel):
    project_id: str
    pipelines: Dict[str, List[str]] = Field(description="Pipeline name → node names")
    edges: List[DependencyEdge]
    pipeline_depends_on: Dict[str, List[str]] = Field(
        default_factory=dict,
        description=(
            "Pipeline name → the pipelines it waits for, declared or inferred from its "
            "datasets: what running it runs first"
        ),
    )


@router.get(
    "/{project_id}/dependencies",
    response_model=ProjectDependenciesResponse,
    dependencies=[Depends(require_permission("pipeline.read"))],
    summary="Dependency graph across the project's pipelines (explicit deps + shared datasets)",
)
async def get_project_dependencies(
    project_id: str,
    svc: ProjectServiceDep,
    node_svc: NodeServiceDep,
) -> ProjectDependenciesResponse:
    specs = svc.list_project_pipelines(project_id)
    nodes = node_svc.list_nodes()
    pipelines, edges = build_dependency_graph(svc.store(project_id).project(), specs)
    return ProjectDependenciesResponse(
        project_id=project_id,
        pipelines=pipelines,
        edges=edges,
        pipeline_depends_on=pipeline_depends_on(specs, nodes),
    )


@router.get(
    "/{project_id}/datasets",
    response_model=DatasetListResponse,
    dependencies=[Depends(require_permission("pipeline.read"))],
    summary="Datasets referenced by a project's pipelines, with their wiring resolved",
    description=(
        "A node declares its I/O as reference names into `input_config` / "
        "`output_config`; this resolves those references and returns the dataset "
        "as a first-class resource — format, filepath, write mode, schema, plus "
        "the node that produces it and every node that consumes it (possibly in "
        "another pipeline of the same project).\n\n"
        "A field is `null` when the registry does not declare it, and "
        "`declared_in` is empty when the reference is dangling. Those are "
        "answers, not gaps to paper over with a default."
    ),
)
async def list_project_datasets(
    project_id: str, svc: ProjectServiceDep, dataset_svc: DatasetServiceDep
) -> DatasetListResponse:
    svc.get_project(project_id)
    return dataset_svc.list_for_project(project_id)


@router.post(
    "/{project_id}/pipelines",
    response_model=ProjectPipelineResponse,
    status_code=201,
    dependencies=[Depends(require_permission("pipeline.write"))],
)
async def create_project_pipeline(
    project_id: str,
    body: ProjectPipelineCreateRequest,
    svc: ProjectServiceDep,
    node_svc: NodeServiceDep,
) -> ProjectPipelineResponse:
    svc.get_project(project_id)
    validate_pipeline(body.name, body.spec, node_svc.list_nodes())
    commit_sha = svc.save_project_pipeline(project_id, body.name, body.spec)
    return ProjectPipelineResponse(
        name=body.name,
        spec=PipelineSpec.model_validate(body.spec),
        project_id=project_id,
        commit_sha=commit_sha or None,
    )


@router.get(
    "/{project_id}/pipelines/{name}",
    response_model=ProjectPipelineResponse,
    dependencies=[Depends(require_permission("pipeline.read"))],
)
async def get_project_pipeline(
    project_id: str, name: str, svc: ProjectServiceDep
) -> ProjectPipelineResponse:
    spec = svc.get_pipeline(project_id, name)
    return ProjectPipelineResponse(
        name=name,
        spec=PipelineSpec.model_validate(spec),
        project_id=project_id,
        commit_sha=svc.get_pipelines_commit_sha(project_id),
    )


@router.put(
    "/{project_id}/pipelines/{name}",
    response_model=ProjectPipelineResponse,
    dependencies=[Depends(require_permission("pipeline.write"))],
)
async def update_project_pipeline(
    project_id: str,
    name: str,
    body: ProjectPipelineUpdateRequest,
    svc: ProjectServiceDep,
    node_svc: NodeServiceDep,
) -> ProjectPipelineResponse:
    svc.get_project(project_id)
    validate_pipeline(name, body.spec, node_svc.list_nodes())
    # A stale `expected_sha` raises ConcurrencyError (409) rather than
    # silently overwriting a concurrent edit.
    commit_sha = svc.save_project_pipeline(
        project_id, name, body.spec, expected_sha=body.expected_sha
    )
    return ProjectPipelineResponse(
        name=name,
        spec=PipelineSpec.model_validate(body.spec),
        project_id=project_id,
        commit_sha=commit_sha or None,
    )


@router.delete(
    "/{project_id}/pipelines/{name}",
    status_code=204,
    dependencies=[Depends(require_permission("pipeline.write"))],
)
async def delete_project_pipeline(
    project_id: str,
    name: str,
    svc: ProjectServiceDep,
    expected_sha: Optional[str] = Query(
        default=None,
        description="Version token the caller last saw. If the pipelines changed "
        "since, the delete is rejected with 409 instead of dropping it blind.",
    ),
) -> None:
    svc.get_project(project_id)
    # 404 when the pipeline is absent; 409 on a stale `expected_sha`.
    svc.delete_project_pipeline(project_id, name, expected_sha=expected_sha)


class PipelineSourceResponse(BaseModel):
    pipeline: str
    file: str = Field(description="Relative to the project root")
    workspace_file: str = Field(description="Relative to the workspace root")
    content: str
    version: str = Field(description="Pass back as `expected_version` to detect a concurrent edit")


class PipelineSourceUpdate(BaseModel):
    content: str = Field(max_length=5 * 1024 * 1024)
    expected_version: Optional[str] = None


class ValidateRequest(BaseModel):
    files: Dict[str, str] = Field(
        default_factory=dict,
        description="Unsaved edits: project-relative path → full text. Validated as if saved.",
    )


class ValidateResponse(BaseModel):
    ok: bool = Field(description="No errors (warnings allowed)")
    problems: List[ProblemModel]


def _pipeline_file(svc: ProjectService, project_id: str, name: str) -> Path:
    """The file itself — found without loading the project, so a project whose
    configuration is broken can still be opened and fixed."""
    from ducta_server.engine.edit import PipelineNotFoundError

    with http_error_on(400):
        validate_identifier(name, field="pipeline")
    path = svc.store(project_id).pipeline_path(name)
    if not path.is_file():
        raise PipelineNotFoundError(f"Pipeline '{name}' not found", detail={"pipeline": name})
    return path


def _relative(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(Path(base).resolve()).as_posix()
    except ValueError:
        return path.as_posix()


@router.get(
    "/{project_id}/pipelines/{name}/source",
    response_model=PipelineSourceResponse,
    summary="A pipeline's file, as written",
    description="The YAML file itself — comments and order included — for editing as text.",
    dependencies=[Depends(require_permission("pipeline.read"))],
)
async def get_pipeline_source(
    project_id: str, name: str, svc: ProjectServiceDep
) -> PipelineSourceResponse:
    from ducta_server.engine.edit import content_version

    path = _pipeline_file(svc, project_id, name)
    store = svc.store(project_id)
    return PipelineSourceResponse(
        pipeline=name,
        file=_relative(path, store.root),
        workspace_file=_relative(path, svc.workspace_path),
        content=path.read_text(encoding="utf-8") if path.exists() else "",
        version=content_version(path),
    )


@router.put(
    "/{project_id}/pipelines/{name}/source",
    response_model=PipelineSourceResponse,
    summary="Replace a pipeline's file",
    description=(
        "Written as given, kept only if the whole project still validates in every "
        "environment (400 with the problems otherwise; the file is restored). Not committed."
    ),
    dependencies=[Depends(require_permission("pipeline.write"))],
)
async def put_pipeline_source(
    project_id: str, name: str, body: PipelineSourceUpdate, svc: ProjectServiceDep
) -> PipelineSourceResponse:
    path = _pipeline_file(svc, project_id, name)
    store = svc.store(project_id)
    version = await asyncio.to_thread(store.write_text, path, body.content, body.expected_version)
    return PipelineSourceResponse(
        pipeline=name,
        file=_relative(path, store.root),
        workspace_file=_relative(path, svc.workspace_path),
        content=body.content,
        version=version,
    )


@router.post(
    "/{project_id}/validate",
    response_model=ValidateResponse,
    summary="Validate the project, with unsaved edits, without writing",
    description=(
        "The format-2 loader in every environment, then each node's `run:` against its "
        "function's signature (read from the syntax tree; nothing is imported). Every "
        "problem carries its file, line, node and, when there is one, a fix."
    ),
    dependencies=[Depends(require_permission("project.read"))],
)
async def validate_project_draft(
    project_id: str, body: ValidateRequest, svc: ProjectServiceDep
) -> ValidateResponse:
    from ducta_server.engine.compile import validate_draft

    # Not get_project(): that loads the configuration, and a project whose
    # configuration is broken is exactly the one that needs validating.
    with http_error_on(400):
        problems = await asyncio.to_thread(validate_draft, svc.store(project_id), body.files)
    # The platform's sections (alerts, sentinel, ai), which Ducta keeps and ignores.
    from ducta_server.project_sections import file_problems

    store = svc.store(project_id)
    problems = list(problems) + await asyncio.to_thread(file_problems, store.root, body.files)
    models = [ProblemModel.from_problem(p) for p in problems]
    return ValidateResponse(ok=not any(m.severity == "error" for m in models), problems=models)
