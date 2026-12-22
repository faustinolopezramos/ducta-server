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

``/projects/{id}/ai/drafts``: the saved drafts; applying one needs ``pipeline.write`` and
writes files without committing them.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, status

from ducta_server.server.dependencies import (
    require_permission,
)
from ducta_server.server.routes._project_deps import ProjectServiceDep
from ducta_server.server.routes.ai.evals import _summary
from ducta_server.server.routes.ai.jobs import _project_root
from ducta_server.server.routes.ai.models import (
    ApplyRequest,
    ApplyResponse,
    AttemptModel,
    DraftFile,
    DraftResponse,
    DraftSummary,
)

router = APIRouter(tags=["AI"])


@router.get(
    "/projects/{project_id}/ai/drafts",
    response_model=List[DraftSummary],
    summary="The project's AI drafts, newest first",
    dependencies=[
        Depends(require_permission("ai.use")),
        Depends(require_permission("pipeline.read")),
    ],
)
async def list_ai_drafts(
    project_id: str, svc: ProjectServiceDep, limit: int = Query(default=50, ge=1, le=200)
) -> List[DraftSummary]:
    from ducta_server.ai.drafts import list_drafts

    root = _project_root(svc, project_id)
    return [_summary(d) for d in await asyncio.to_thread(list_drafts, root, limit)]


@router.get(
    "/projects/{project_id}/ai/drafts/{draft_id}",
    response_model=DraftResponse,
    summary="One draft: its files, diff against the project, problems and attempts",
    dependencies=[
        Depends(require_permission("ai.use")),
        Depends(require_permission("pipeline.read")),
    ],
)
async def get_ai_draft(project_id: str, draft_id: str, svc: ProjectServiceDep) -> DraftResponse:
    from ducta_server.ai.drafts import load_draft, read_text, text_sha

    root = _project_root(svc, project_id)

    def build() -> DraftResponse:
        draft = load_draft(root, draft_id)
        stale = (
            []
            if draft.applied_at
            else [rel for rel, sha in draft.base.items() if text_sha(read_text(root / rel)) != sha]
        )
        return DraftResponse(
            **_summary(draft).model_dump(),
            notes=draft.notes,
            evidence=draft.evidence,
            verification=draft.verification,
            new_datasets=draft.new_datasets,
            file_contents=[
                DraftFile(
                    path=rel,
                    content=text,
                    change="modified" if draft.base.get(rel) else "added",
                )
                for rel, text in draft.files.items()
            ],
            diff="" if draft.applied_at else draft.diff(root),
            problems=draft.problems,
            blocking=draft.blocking,
            attempts=[AttemptModel(**a.__dict__) for a in draft.attempts],
            raw_answer=draft.raw_answer,
            stale_files=stale,
            **_blueprint_fields(draft),
            added=_extension_added(root, draft),
        )

    return await asyncio.to_thread(build)


def _extension_added(root: Path, draft: Any) -> Optional[Dict[str, Any]]:
    if draft.kind != "extend" or draft.applied_at:
        return None
    from ducta_server.ai.extend import extension_summary

    return extension_summary(root, draft)


def _blueprint_fields(draft: Any) -> Dict[str, Any]:
    """A blueprint draft's design, read by Ducta — what the UI shows instead of files."""
    if draft.kind != "blueprint":
        return {}
    from ducta_server.agents.architect.design import blueprint_of
    from ducta_server.ai.errors import AIError

    warnings = [w for w in (draft.evidence or "").split("; ") if w]
    try:
        bp = blueprint_of(draft)
    except AIError:
        return {"warnings": warnings}
    return {"blueprint": bp.to_dict(), "blueprint_yaml": bp.to_yaml(), "warnings": warnings}


@router.post(
    "/projects/{project_id}/ai/drafts/{draft_id}/apply",
    response_model=ApplyResponse,
    summary="Write a draft's files to the project",
    description="Refused (409) if a file it touches changed since it was made, or (400) if — "
    "checked again now, against the project as it is — it does not validate and `force` is "
    "not set. Not committed.",
    dependencies=[
        Depends(require_permission("ai.use")),
        Depends(require_permission("pipeline.write")),
    ],
)
async def apply_ai_draft(
    project_id: str, draft_id: str, body: ApplyRequest, svc: ProjectServiceDep
) -> ApplyResponse:
    from ducta_server.ai.apply import apply_draft
    from ducta_server.ai.drafts import load_draft

    root = _project_root(svc, project_id)

    def run() -> List[str]:
        return apply_draft(root, load_draft(root, draft_id), force=body.force)

    files = await asyncio.to_thread(run)
    return ApplyResponse(draft_id=draft_id, files=files)


@router.delete(
    "/projects/{project_id}/ai/drafts/{draft_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Discard a draft",
    dependencies=[
        Depends(require_permission("ai.use")),
        Depends(require_permission("pipeline.read")),
    ],
)
async def delete_ai_draft(project_id: str, draft_id: str, svc: ProjectServiceDep) -> None:
    from ducta_server.ai.drafts import delete_draft

    root = _project_root(svc, project_id)
    await asyncio.to_thread(delete_draft, root, draft_id)
