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

Reviews of a pipeline or a node, documentation gaps and run explanations.
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from ducta_server.server.dependencies import (
    require_permission,
)
from ducta_server.server.routes._project_deps import ProjectServiceDep
from ducta_server.server.routes.ai.jobs import _project_root
from ducta_server.server.routes.ai.models import DocsGaps, ExplanationResponse

router = APIRouter(tags=["AI"])


@router.post(
    "/projects/{project_id}/ai/reviews/{pipeline}/checks",
    summary="Ducta's own checks of a whole pipeline, without a model (answers at once)",
    description="Every node's checks plus the pipeline's own (no owner, nodes with no "
    "description, nothing checking its data). Kept as the pipeline's last review. Needs no "
    "AI provider.",
    dependencies=[
        Depends(require_permission("ai.use")),
        Depends(require_permission("pipeline.read")),
    ],
)
async def check_pipeline(
    project_id: str, pipeline: str, svc: ProjectServiceDep, env: str = "dev"
) -> Dict[str, Any]:
    from ducta_server.ai.pipeline_review import review_pipeline, save_pipeline_review

    root = _project_root(svc, project_id)

    def run() -> Dict[str, Any]:
        found = review_pipeline(root, pipeline, None, env=env)
        save_pipeline_review(root, found)
        return found.to_dict()

    return await asyncio.to_thread(run)


@router.get(
    "/projects/{project_id}/ai/reviews/{pipeline}/{node}",
    summary="The last review of a node, if there was one",
    dependencies=[
        Depends(require_permission("ai.use")),
        Depends(require_permission("pipeline.read")),
    ],
)
async def get_review(
    project_id: str, pipeline: str, node: str, svc: ProjectServiceDep
) -> Dict[str, Any]:
    from ducta_server.ai.review import load_review

    root = _project_root(svc, project_id)
    found = await asyncio.to_thread(load_review, root, pipeline, node)
    if found is None:
        raise HTTPException(status_code=404, detail=f"No review of {pipeline}.{node} yet")
    return found.to_dict()


@router.post(
    "/projects/{project_id}/ai/reviews/{pipeline}/{node}/checks",
    summary="Ducta's own checks of a node, without a model (answers at once)",
    description="The findings Ducta is certain of: a retried node that appends, runs near "
    "their timeout, I/O or collect() inside the function, a credential in the code… Kept "
    "as the node's last review. Needs no AI provider.",
    dependencies=[
        Depends(require_permission("ai.use")),
        Depends(require_permission("pipeline.read")),
    ],
)
async def check_node(
    project_id: str, pipeline: str, node: str, svc: ProjectServiceDep, env: str = "dev"
) -> Dict[str, Any]:
    from ducta_server.ai.review import review_node, save_review

    root = _project_root(svc, project_id)

    def run() -> Dict[str, Any]:
        found = review_node(root, pipeline, node, None, env=env)
        save_review(root, found)
        return found.to_dict()

    return await asyncio.to_thread(run)


@router.get(
    "/projects/{project_id}/ai/docs-gaps",
    response_model=DocsGaps,
    summary="How many datasets, pipelines and nodes have no description",
    dependencies=[
        Depends(require_permission("ai.use")),
        Depends(require_permission("pipeline.read")),
    ],
)
async def get_docs_gaps(project_id: str, svc: ProjectServiceDep) -> DocsGaps:
    from ducta_server.ai.proposals import docs_facts

    root = _project_root(svc, project_id)

    def count() -> DocsGaps:
        try:
            facts = docs_facts(root, columns=False, limit=10_000)
        except Exception:  # noqa: BLE001 — a project that does not load has nothing to count
            return DocsGaps(datasets=0, pipelines=0, nodes=0)
        return DocsGaps(
            datasets=len(facts.datasets),
            pipelines=sum(1 for p in facts.pipelines.values() if p.get("needs")),
            nodes=sum(len(p.get("nodes") or {}) for p in facts.pipelines.values()),
        )

    return await asyncio.to_thread(count)


@router.get(
    "/projects/{project_id}/ai/explanations/{execution_id}",
    response_model=ExplanationResponse,
    summary="The kept explanation of a failed run, if one was asked for",
    dependencies=[
        Depends(require_permission("ai.use")),
        Depends(require_permission("execution.read")),
    ],
)
async def get_explanation(
    project_id: str, execution_id: str, svc: ProjectServiceDep
) -> ExplanationResponse:
    from ducta_server.ai.explain import load_explanation

    root = _project_root(svc, project_id)
    found = await asyncio.to_thread(load_explanation, root, execution_id)
    if found is None:
        raise HTTPException(status_code=404, detail=f"No explanation for run '{execution_id}'")
    return ExplanationResponse(
        execution_id=execution_id,
        text=found.text,
        model=found.model,
        created_at=found.created_at,
        usage=found.usage,
        prompt_version=found.prompt_version,
    )
