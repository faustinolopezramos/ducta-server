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

``/ai/evals``: ``ducta-server eval`` for the server's model, as a job on Ducta's template
project, and the reports kept in ``~/.ducta/ai/evals``. Admins only (``ai.configure``).
"""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status

from ducta_server.server.dependencies import (
    CurrentUserDep,
    require_permission,
)
from ducta_server.server.routes.ai.jobs import (
    _EXECUTOR,
    _eval_jobs,
    _jobs,
    _now,
    _owner,
)
from ducta_server.server.routes.ai.models import (
    _MAX_RUNNING,
    DraftSummary,
    EvalRequest,
    JobResponse,
)

router = APIRouter(tags=["AI"])


def _eval_root() -> Path:
    from ducta_server.ai.evals import reports_dir

    return reports_dir()


def _report(report_id: str) -> Any:
    """A kept report by its id — never a path, which the CLI also accepts."""
    from ducta_server.ai.evals import REPORT_ID, load_report

    if not REPORT_ID.match(report_id):
        raise HTTPException(status_code=404, detail=f"No eval report '{report_id}'")
    return load_report(report_id)


@router.get(
    "/ai/evals/cases",
    summary="The cases an evaluation can run",
    dependencies=[Depends(require_permission("ai.configure"))],
)
async def list_eval_cases() -> List[Dict[str, Any]]:
    from ducta_server.ai.evals import CASES

    return [{"id": c.id, "kind": c.kind, "prompt": c.prompt, "about": c.about} for c in CASES]


@router.post(
    "/ai/evals",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Measure the server's model on Ducta's template projects",
    description="Returns at once; poll GET /ai/evals/jobs/{job_id}. Each case runs on a fresh "
    "copy of the medallion_basic template in a temporary folder: nothing of any project is "
    "read or changed. With a remote model the template is sent to it, so `confirm_remote` "
    "must be true (409 otherwise). The report is kept: GET /ai/evals.",
    dependencies=[Depends(require_permission("ai.configure"))],
)
async def start_eval(body: EvalRequest, current_user: CurrentUserDep) -> JobResponse:
    from ducta_server.ai import evals
    from ducta_server.ai.config import load_config
    from ducta_server.ai.errors import AICancelledError, AIError
    from ducta_server.ai.providers import make_provider

    cases = evals.select(body.cases)
    config = await asyncio.to_thread(load_config)
    config.require_model()
    if not config.is_local and not body.confirm_remote:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"The eval sends {evals.templates_sent(cases)} (no project's "
            f"files) to {config.endpoint}, {len(cases) * body.repeat} run(s), several requests "
            "each. Send confirm_remote: true to run it.",
        )
    provider = make_provider(config)
    if _jobs.running() + _eval_jobs.running() >= _MAX_RUNNING:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Other drafts are being generated; try again when they finish",
        )
    root = _eval_root()
    job = JobResponse(
        id=uuid.uuid4().hex[:12],
        project_id="",
        kind="eval",
        status="running",
        started_at=_now(),
        model=config.model,
        is_local=config.is_local,
        evaluation={"cases": [c.id for c in cases], "repeat": body.repeat, "results": []},
    )
    await asyncio.to_thread(_eval_jobs.add, root, job, _owner(current_user))
    done: List[Dict[str, Any]] = []

    def report(result: Any) -> None:
        from dataclasses import asdict

        done.append({**asdict(result), "flaky": result.flaky})
        _eval_jobs.update(root, job.id, evaluation={**(job.evaluation or {}), "results": done})

    def stop() -> bool:
        return _eval_jobs.cancelled(root, job.id)

    def work() -> None:
        try:
            found = evals.run_eval(
                provider, cases, repeat=body.repeat, on_result=report, should_stop=stop
            )
            if stop():
                raise AICancelledError("Stopped")
            found.source = "server"
            evals.save_report(found)
            _eval_jobs.finish(
                root,
                job.id,
                status="done",
                ok=found.passed == len(found.results),
                evaluation={
                    **(job.evaluation or {}),
                    "results": done,
                    "report_id": found.id,
                    "summary": found.summary(),
                },
                finished_at=_now(),
            )
        except AICancelledError as e:
            _eval_jobs.finish(root, job.id, status="cancelled", error=e.message, finished_at=_now())
        except AIError as e:
            _eval_jobs.finish(root, job.id, status="failed", error=e.message, finished_at=_now())
        except Exception as e:  # noqa: BLE001 — a job never takes the server down
            _eval_jobs.finish(
                root, job.id, status="failed", error=f"Unexpected error: {e}", finished_at=_now()
            )

    _EXECUTOR.submit(work)
    return job


def _eval_job(job_id: str) -> JobResponse:
    found = _eval_jobs.read(_eval_root(), job_id)
    if found is None:
        raise HTTPException(status_code=404, detail=f"No eval job '{job_id}'")
    return found[0]


@router.get(
    "/ai/evals/jobs/{job_id}",
    response_model=JobResponse,
    summary="An evaluation: its cases' results so far, and its report when done",
    dependencies=[Depends(require_permission("ai.configure"))],
)
async def get_eval_job(job_id: str) -> JobResponse:
    return await asyncio.to_thread(_eval_job, job_id)


@router.delete(
    "/ai/evals/jobs/{job_id}",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Stop an evaluation",
    description="It reads as cancelled at once and no report is kept; a request already sent "
    "to the model is not interrupted, but no further one is made.",
    dependencies=[Depends(require_permission("ai.configure"))],
)
async def cancel_eval_job(job_id: str) -> JobResponse:
    job = await asyncio.to_thread(_eval_job, job_id)
    if job.status != "running":
        return job
    return await asyncio.to_thread(_eval_jobs.cancel, _eval_root(), job_id) or job


@router.get(
    "/ai/evals",
    summary="The kept evaluation reports, newest first (CLI and server alike)",
    dependencies=[Depends(require_permission("ai.configure"))],
)
async def list_evals() -> List[Dict[str, Any]]:
    from ducta_server.ai.evals import list_reports

    return [r.head() for r in await asyncio.to_thread(list_reports)]


@router.get(
    "/ai/evals/compare",
    summary="What changed from report a to report b, case by case",
    description="Without `a`, b is compared with the same model's previous report.",
    dependencies=[Depends(require_permission("ai.configure"))],
)
async def compare_evals(b: str, a: Optional[str] = None) -> Dict[str, Any]:
    from ducta_server.ai.evals import compare, previous_report

    def run() -> Dict[str, Any]:
        after = _report(b)
        before = _report(a) if a else previous_report(after)
        if before is None:
            raise HTTPException(
                status_code=404, detail=f"No earlier report of {after.model} to compare with"
            )
        return compare(before, after)

    return await asyncio.to_thread(run)


@router.get(
    "/ai/evals/{report_id}",
    summary="One kept evaluation report",
    dependencies=[Depends(require_permission("ai.configure"))],
)
async def get_eval(report_id: str) -> Dict[str, Any]:
    found = await asyncio.to_thread(_report, report_id)
    data: Dict[str, Any] = found.to_dict()
    return data


def _summary(draft: Any) -> DraftSummary:
    return DraftSummary(
        id=draft.id,
        kind=draft.kind,
        request=draft.request,
        pipeline=draft.pipeline,
        target=draft.target,
        env=draft.env,
        provider=draft.provider,
        model=draft.model,
        created_at=draft.created_at,
        ok=draft.ok,
        files=list(draft.files),
        applied_at=draft.applied_at,
        revision_of=draft.revision_of,
        usage=draft.usage,
        prompt_version=draft.prompt_version,
    )
