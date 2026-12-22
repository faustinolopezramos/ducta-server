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

``/projects/{id}/ai/jobs``: a draft takes minutes with a local model, so it runs as a job
the client polls; each validation attempt shows up as it ends.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Request, status

from ducta_server.ai.paths import ai_dir
from ducta_server.server.dependencies import (
    CurrentUserDep,
    get_execution_manager,
    require_permission,
)
from ducta_server.server.routes._project_deps import ProjectServiceDep
from ducta_server.server.routes.ai.models import (
    _MAX_JOBS,
    _MAX_RUNNING,
    AttemptModel,
    JobRequest,
    JobResponse,
)
from ducta_server.timeutil import utc_iso

router = APIRouter(tags=["AI"])


_JOB_ID = re.compile(r"^[0-9a-f]{12}\Z")


def _jobs_dir(root: Path) -> Path:
    return ai_dir(root, "jobs")


class _Jobs:
    """Draft jobs, written through to ``.ducta/ai/jobs/`` in the project.

    The worker thread that runs a job lives in one server process, but any
    process (another uvicorn worker) can read its progress and ask it to stop:
    the file is the job, and ``<id>.cancel`` next to it is the request to stop.
    A restart loses running jobs (they read as failed), never saved drafts.
    *folder* says where a root's jobs go (evaluations keep theirs by the reports).
    """

    def __init__(self, folder: Callable[[Path], Path] = _jobs_dir) -> None:
        self._live: Dict[str, Path] = {}  # running here: job id → project root
        self._lock = threading.RLock()
        self._folder = folder

    def running(self) -> int:
        with self._lock:
            return len(self._live)

    def _path(self, root: Path, job_id: str) -> Path:
        return self._folder(root) / f"{job_id}.json"

    def _write(self, root: Path, job: JobResponse, owner: Optional[str]) -> None:
        path = self._path(root, job.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"job": job.model_dump(), "owner": owner}), encoding="utf-8")
        tmp.replace(path)

    def add(self, root: Path, job: JobResponse, owner: Optional[str]) -> None:
        with self._lock:
            self._live[job.id] = root
            self._write(root, job, owner)
            finished = sorted(
                (p for p in self._folder(root).glob("*.json") if p.stem not in self._live),
                key=lambda p: p.stat().st_mtime,
            )
            for old in finished[: max(0, len(finished) - _MAX_JOBS)]:
                old.unlink(missing_ok=True)
                old.with_suffix(".cancel").unlink(missing_ok=True)

    def read(self, root: Path, job_id: str) -> Optional[Tuple[JobResponse, Optional[str]]]:
        """The job and who started it, or ``None``."""
        if not _JOB_ID.match(job_id):
            return None
        try:
            data = json.loads(self._path(root, job_id).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        job = JobResponse(**data["job"])
        if job.status == "running":
            with self._lock:
                orphan = job_id not in self._live
            # Running in no process of this server and silent for long: lost to a restart.
            age = datetime.now(timezone.utc).timestamp() - self._path(root, job_id).stat().st_mtime
            if orphan and age > 4 * 3600:
                job.status, job.error = "failed", "The server restarted while drafting"
        return job, data.get("owner")

    def finish(self, root: Path, job_id: str, **fields: Any) -> None:
        """The worker is done: record how, unless the job was stopped meanwhile."""
        with self._lock:
            self._live.pop(job_id, None)
            found = self.read(root, job_id)
            if found is None:
                return
            job, owner = found
            if job.status == "cancelled":
                return
            for key, value in fields.items():
                setattr(job, key, value)
            self._write(root, job, owner)

    def add_attempt(self, root: Path, job_id: str, attempt: AttemptModel) -> None:
        with self._lock:
            found = self.read(root, job_id)
            if found is None:
                return
            job, owner = found
            job.attempts.append(attempt)
            self._write(root, job, owner)

    def update(self, root: Path, job_id: str, **fields: Any) -> None:
        """Progress of a running job (it stays running), unless it was stopped."""
        with self._lock:
            found = self.read(root, job_id)
            if found is None or found[0].status != "running":
                return
            job, owner = found
            for key, value in fields.items():
                setattr(job, key, value)
            self._write(root, job, owner)

    def cancel(self, root: Path, job_id: str) -> Optional[JobResponse]:
        """Ask the worker to stop, and show the job as stopped from now on."""
        with self._lock:
            self._path(root, job_id).with_suffix(".cancel").touch()
            found = self.read(root, job_id)
            if found is None:
                return None
            job, owner = found
            if job.status == "running":
                job.status, job.error, job.finished_at = "cancelled", "Stopped", _now()
                self._write(root, job, owner)
            return job

    def cancelled(self, root: Path, job_id: str) -> bool:
        return self._path(root, job_id).with_suffix(".cancel").exists()


_jobs = _Jobs()


#: Evaluations of the server's model: their root is the reports folder.
_eval_jobs = _Jobs(folder=lambda root: root / "jobs")


#: Draft jobs get their own threads: they take minutes, and the event loop's
#: default executor serves every ``asyncio.to_thread`` call of the API.
_EXECUTOR = ThreadPoolExecutor(max_workers=_MAX_RUNNING, thread_name_prefix="ducta-server")


def _now() -> str:
    return utc_iso("seconds")


def _project_root(svc: Any, project_id: str) -> Path:
    return Path(svc.store(project_id).root)


def _format_run_errors(execution: Any, summary: Optional[Dict[str, Any]]) -> str:
    """A failed execution's errors as text the model can read."""
    parts: List[str] = []
    for err in (summary or {}).get("errors") or []:
        head = " ".join(
            str(err.get(k)) for k in ("node_id", "error_type", "message") if err.get(k)
        ).strip()
        trace = str(err.get("traceback") or "")[-3000:]
        parts.append(head + ("\n" + trace if trace else ""))
    if not parts and getattr(execution, "error", None):
        parts.append(str(execution.error))
    return "\n\n".join(parts)


class _JobRun:
    """Everything a job needs, gathered by :func:`start_job` before it is queued."""

    def __init__(self, **values: Any) -> None:
        self.root: Path = values["root"]
        self.body: "JobRequest" = values["body"]
        self.provider: Any = values["provider"]
        self.report: Callable[[Any], None] = values["report"]
        self.stop: Callable[[], bool] = values["stop"]
        self.previous: Any = values["previous"]
        self.error: str = values["error"]
        self.diagnosis: Dict[str, Any] = values["diagnosis"]
        self.user: Any = values["user"]

    def drafting(self) -> Dict[str, Any]:
        """The keyword arguments every drafting function takes."""
        return {
            "max_attempts": self.body.max_attempts,
            "on_attempt": self.report,
            "should_stop": self.stop,
        }

    def check_stop(self) -> None:
        if self.stop():
            from ducta_server.ai.errors import AICancelledError

            raise AICancelledError("Stopped")


def _job_sentinel_propose(run: _JobRun) -> Dict[str, Any]:
    from ducta_server.agents.sentinel.propose import propose_for

    who = str(getattr(run.user, "username", None) or getattr(run.user, "id", None) or "user")
    linked = propose_for(
        run.root,
        run.body.incident_id or "",
        provider=run.provider,
        requested_by=who,
        should_stop=run.stop,
    )
    return {
        "ok": bool(linked.get("explanation") or linked.get("draft")),
        "draft_id": linked.get("draft"),
    }


def _job_review_pipeline(run: _JobRun) -> Dict[str, Any]:
    from ducta_server.ai.pipeline_review import review_pipeline, save_pipeline_review

    reviewed = review_pipeline(
        run.root,
        run.body.pipeline or "",
        run.provider,
        env=run.body.env or "dev",
        note=run.body.note or "",
    )
    run.check_stop()
    save_pipeline_review(run.root, reviewed)
    return {"ok": True, "review": reviewed.to_dict(), "model": reviewed.model}


def _job_review(run: _JobRun) -> Dict[str, Any]:
    from ducta_server.ai.review import review_node, save_review

    found = review_node(
        run.root,
        run.body.pipeline or "",
        run.body.node or "",
        run.provider,
        env=run.body.env or "dev",
        note=run.body.note or "",
    )
    run.check_stop()
    save_review(run.root, found)
    return {"ok": True, "review": found.to_dict(), "model": found.model}


def _job_explain(run: _JobRun) -> Dict[str, Any]:
    from ducta_server.ai.explain import explain_failure, save_explanation

    explanation = explain_failure(
        run.root, run.diagnosis, run.error, run.provider, note=run.body.note or ""
    )
    run.check_stop()
    save_explanation(run.root, run.body.execution_id or "", explanation)
    return {"ok": True, "explanation": explanation.text, "model": explanation.model}


def _job_quality(run: _JobRun) -> Any:
    from ducta_server.ai.proposals import propose_quality

    return propose_quality(
        run.root,
        run.body.pipeline or "",
        run.body.node or "",
        run.provider,
        env=run.body.env or "dev",
        note=run.body.note or "",
        **run.drafting(),
    )


def _job_docs(run: _JobRun) -> Any:
    from ducta_server.ai.proposals import propose_docs

    return propose_docs(
        run.root,
        run.provider,
        env=run.body.env or "dev",
        note=run.body.note or "",
        **run.drafting(),
    )


def _job_intent_compile(run: _JobRun) -> Any:
    from ducta_server.intent.compile import compile_intent

    return compile_intent(
        run.root,
        run.body.intent or "",
        run.provider,
        note=run.body.note or "",
        env=run.body.env or "dev",
        **run.drafting(),
    )


def _job_architect_plan(run: _JobRun) -> Any:
    from ducta_server.agents.architect.design import design

    # May raise NeedsAnswers: the job then ends with the model's questions.
    return design(
        run.root, run.body.request or "", run.provider, note=run.body.note or "", **run.drafting()
    )


def _job_architect_build(run: _JobRun) -> Any:
    from ducta_server.agents.architect.build import build
    from ducta_server.agents.architect.design import blueprint_of

    return build(
        run.root,
        blueprint_of(run.previous),
        run.provider,
        blueprint_id=run.previous.id,
        **run.drafting(),
    )


def _job_extend(run: _JobRun) -> Any:
    from ducta_server.ai.extend import extend

    return extend(
        run.root, run.body.pipeline or "", run.body.request or "", run.provider, **run.drafting()
    )


def _job_new(run: _JobRun) -> Any:
    # An intent, not code: a person checks its examples, then compiles it.
    from ducta_server.intent.draft import draft_intent

    return draft_intent(
        run.root, run.body.request or "", run.provider, env=run.body.env or "dev", **run.drafting()
    )


def _job_revise(run: _JobRun) -> Any:
    from ducta_server.ai.revise import revise

    return revise(run.root, run.previous, run.body.note or "", run.provider, **run.drafting())


def _job_fix(run: _JobRun) -> Any:
    from ducta_server.ai.builder import fix

    return fix(
        run.root,
        run.body.pipeline or "",
        run.provider,
        note=run.body.note or "",
        error=run.error,
        **run.drafting(),
    )


#: Jobs whose result is a draft (saved, then reviewed and applied by a person).
# ── what each kind of job needs ─────────────────────────────────────────────


def _blank(text: Optional[str]) -> bool:
    return not (text or "").strip()


def _intent_name_problem(body: JobRequest) -> Optional[str]:
    from ducta_server.engine.compile import valid_name

    return (
        None
        if valid_name(body.intent or "")
        else "Name the intent to compile (letters, digits and _)"
    )


class _Prepared:
    """What a job's ``prepare`` gathers on the request, before the job is queued."""

    def __init__(self, body: JobRequest) -> None:
        self.previous: Any = None
        self.error: str = body.error or ""
        self.diagnosis: Dict[str, Any] = {}


#: ``prepare(root, body, request, user, prepared)``: reads what the job needs now, on
#: the request (a draft, an incident, a run's errors), or raises.
Prepare = Callable[[Path, JobRequest, Request, Any, _Prepared], Awaitable[None]]


async def _prepare_incident(
    root: Path, body: JobRequest, request: Request, user: Any, prepared: _Prepared
) -> None:
    from ducta_server.agents.sentinel.incidents import Incidents
    from ducta_server.ai.errors import AINotFoundError

    if (
        not body.incident_id
        or (await asyncio.to_thread(Incidents(root).get, body.incident_id)) is None
    ):
        raise AINotFoundError(f"No incident {body.incident_id or ''}".strip())


async def _prepare_blueprint(
    root: Path, body: JobRequest, request: Request, user: Any, prepared: _Prepared
) -> None:
    from ducta_server.ai.drafts import load_draft
    from ducta_server.ai.errors import AIConfigError

    prepared.previous = await asyncio.to_thread(load_draft, root, body.draft_id or "")
    if prepared.previous.kind != "blueprint":
        raise AIConfigError(f"Draft {prepared.previous.id} is not a blueprint")


async def _prepare_draft(
    root: Path, body: JobRequest, request: Request, user: Any, prepared: _Prepared
) -> None:
    from ducta_server.ai.drafts import load_draft

    prepared.previous = await asyncio.to_thread(load_draft, root, body.draft_id or "")


async def _run_errors(
    root: Path, execution_id: str, request: Request, user: Any
) -> Tuple[Any, Any, str]:
    """The run, its manager and its errors as the model reads them (the run's output,
    protected or not, is noted for the audit: it goes to the model)."""
    from ducta_server.server.routes.execution import note_protected_run_output

    exec_manager = get_execution_manager(request)
    user_id = user.id if user else None
    execution = await exec_manager.load_execution(execution_id, user_id=user_id)
    note_protected_run_output(execution, root=root)
    summary = exec_manager.get_execution_errors(execution_id, user_id=user_id)
    return execution, exec_manager, _format_run_errors(execution, summary)


async def _prepare_explain(
    root: Path, body: JobRequest, request: Request, user: Any, prepared: _Prepared
) -> None:
    from ducta_server.server.routes.execution import build_diagnosis

    execution, exec_manager, errors = await _run_errors(
        root, body.execution_id or "", request, user
    )
    prepared.diagnosis = await asyncio.to_thread(build_diagnosis, execution, exec_manager, root)
    prepared.error = errors


async def _prepare_fix(
    root: Path, body: JobRequest, request: Request, user: Any, prepared: _Prepared
) -> None:
    # Only with a run: the execution manager is not needed to draft anything else.
    if body.execution_id:
        _, _, errors = await _run_errors(root, body.execution_id, request, user)
        prepared.error = (prepared.error + "\n\n" + errors).strip()


@dataclass(frozen=True)
class JobKind:
    """One kind of AI job: what it needs, who may start it, and what it runs."""

    #: Draws up a draft (saved), or, with ``result``, returns the job's own fields.
    run: Callable[[_JobRun], Any]
    #: Why the request cannot start this job (what it leaves out), or None.
    requires: Callable[[JobRequest], Optional[str]] = lambda body: None
    result: bool = False
    #: It hands the environment's data (statistics, column names) to the model and back
    #: to the caller: the rows' read permission applies.
    reads_rows: bool = False
    #: A permission besides ``ai.use`` and ``project.read``.
    permission: Optional[str] = None
    prepare: Optional[Prepare] = None
    #: It validates and retries (a draft); an answer has no attempts.
    attempts: bool = True
    #: The request's fields kept on the job (what it is about).
    remembers: Tuple[str, ...] = ()


JOB_KINDS: Dict[str, JobKind] = {
    "new": JobKind(
        _job_new, lambda b: "Describe the pipeline to build" if _blank(b.request) else None
    ),
    "fix": JobKind(
        _job_fix,
        lambda b: None if b.pipeline else "Name the pipeline to fix",
        prepare=_prepare_fix,
    ),
    "revise": JobKind(
        _job_revise,
        lambda b: (
            "Name the draft to revise and say what to change"
            if not b.draft_id or _blank(b.note)
            else None
        ),
        prepare=_prepare_draft,
    ),
    "quality": JobKind(
        _job_quality,
        lambda b: (
            None
            if b.pipeline and b.node
            else "Name the pipeline and the node whose checks to propose"
        ),
        reads_rows=True,
    ),
    "docs": JobKind(_job_docs, reads_rows=True),
    "extend": JobKind(
        _job_extend,
        lambda b: (
            "Name the pipeline and say what the new nodes should do"
            if not b.pipeline or _blank(b.request)
            else None
        ),
    ),
    "architect_plan": JobKind(
        _job_architect_plan, lambda b: "Describe what to build" if _blank(b.request) else None
    ),
    "architect_build": JobKind(
        _job_architect_build,
        lambda b: None if b.draft_id else "Name the blueprint draft to build",
        prepare=_prepare_blueprint,
    ),
    "intent_compile": JobKind(_job_intent_compile, _intent_name_problem, reads_rows=True),
    "sentinel_propose": JobKind(
        _job_sentinel_propose,
        result=True,
        permission="sentinel.read",
        prepare=_prepare_incident,
        remembers=("incident_id",),
    ),
    "review_pipeline": JobKind(
        _job_review_pipeline,
        lambda b: None if b.pipeline else "Name the pipeline to review",
        result=True,
        attempts=False,
    ),
    "review": JobKind(
        _job_review,
        lambda b: None if b.pipeline and b.node else "Name the pipeline and the node to review",
        result=True,
        attempts=False,
    ),
    "explain": JobKind(
        _job_explain,
        lambda b: None if b.execution_id else "Name the failed execution to explain",
        result=True,
        prepare=_prepare_explain,
        attempts=False,
        remembers=("execution_id",),
    ),
}


@router.post(
    "/projects/{project_id}/ai/jobs",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start a draft (a new pipeline, a fix, a node's checks, descriptions) or an explanation",
    description="Returns at once; poll GET …/ai/jobs/{job_id}. A draft is saved and validated "
    "but not written; an explanation (kind `explain`) changes nothing and is kept per run.",
    dependencies=[
        Depends(require_permission("ai.use")),
        Depends(require_permission("project.read")),
    ],
)
async def start_job(
    project_id: str,
    body: JobRequest,
    svc: ProjectServiceDep,
    request: Request,
    current_user: CurrentUserDep,
) -> JobResponse:
    from ducta_server.ai.config import load_config
    from ducta_server.ai.errors import AIConfigError
    from ducta_server.ai.providers import make_provider

    root = _project_root(svc, project_id)
    kind = JOB_KINDS[body.kind]
    if kind.reads_rows:
        from ducta_server.server.services.data_access import check_can_read_rows

        check_can_read_rows(current_user, body.env or "dev", root)
    missing = kind.requires(body)
    if missing:
        raise AIConfigError(missing)
    if (
        kind.permission
        and current_user is not None
        and not current_user.has_permission(kind.permission)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Permission '{kind.permission}' required",
        )
    prepared = _Prepared(body)
    if kind.prepare is not None:
        await kind.prepare(root, body, request, current_user, prepared)

    config = await asyncio.to_thread(load_config)
    config.require_model()
    provider = make_provider(config)
    if _jobs.running() + _eval_jobs.running() >= _MAX_RUNNING:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Other drafts are being generated; try again when they finish",
        )

    job = JobResponse(
        id=uuid.uuid4().hex[:12],
        project_id=project_id,
        kind=body.kind,
        status="running",
        started_at=_now(),
        model=config.model,
        is_local=config.is_local,
        max_attempts=body.max_attempts or config.max_attempts if kind.attempts else 0,
        **{field: getattr(body, field) for field in kind.remembers},
    )
    await asyncio.to_thread(_jobs.add, root, job, _owner(current_user))

    def report(attempt: Any) -> None:
        _jobs.add_attempt(root, job.id, AttemptModel(**attempt.__dict__))

    def stop() -> bool:
        return _jobs.cancelled(root, job.id)

    run = _JobRun(
        root=root,
        body=body,
        provider=provider,
        report=report,
        stop=stop,
        previous=prepared.previous,
        error=prepared.error,
        diagnosis=prepared.diagnosis,
        user=current_user,
    )
    _EXECUTOR.submit(_work, root, job.id, kind, run)
    return job


def _work(root: Path, job_id: str, kind: JobKind, run: _JobRun) -> None:
    """The job, on the executor: its result or its draft recorded, or why it ended."""
    from ducta_server.agents.architect.design import NeedsAnswers
    from ducta_server.ai.drafts import save_draft
    from ducta_server.ai.errors import AICancelledError, AIError

    try:
        if kind.result:
            _jobs.finish(root, job_id, status="done", finished_at=_now(), **kind.run(run))
            return
        draft = kind.run(run)
        run.check_stop()
        save_draft(root, draft)
        _jobs.finish(
            root, job_id, status="done", draft_id=draft.id, ok=draft.ok, finished_at=_now()
        )
    except NeedsAnswers as asked:
        # Ducta Architect asks before it designs: the questions are the job's result.
        _jobs.finish(
            root, job_id, status="done", ok=False, questions=asked.questions, finished_at=_now()
        )
    except AICancelledError as e:
        _jobs.finish(root, job_id, status="cancelled", error=e.message, finished_at=_now())
    except AIError as e:
        _jobs.finish(root, job_id, status="failed", error=e.message, finished_at=_now())
    except Exception as e:  # noqa: BLE001 — a job never takes the server down
        _jobs.finish(
            root, job_id, status="failed", error=f"Unexpected error: {e}", finished_at=_now()
        )


def _owner(user: Any) -> Optional[str]:
    return str(user.id) if user is not None and getattr(user, "id", None) is not None else None


def _visible_job(root: Path, project_id: str, job_id: str, user: Any) -> JobResponse:
    """The job, if it is this project's and *user* started it (or configures AI)."""
    found = _jobs.read(root, job_id)
    if found is not None:
        job, owner = found
        mine = owner is None or owner == _owner(user) or user.has_permission("ai.configure")
        if job.project_id == project_id and mine:
            return job
    raise HTTPException(status_code=404, detail=f"No AI job '{job_id}'")


@router.get(
    "/projects/{project_id}/ai/jobs/{job_id}",
    response_model=JobResponse,
    summary="A draft job: its attempts so far, and its draft when done",
    dependencies=[Depends(require_permission("ai.use"))],
)
async def get_job(
    project_id: str, job_id: str, svc: ProjectServiceDep, current_user: CurrentUserDep
) -> JobResponse:
    root = _project_root(svc, project_id)
    return await asyncio.to_thread(_visible_job, root, project_id, job_id, current_user)


@router.delete(
    "/projects/{project_id}/ai/jobs/{job_id}",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Stop a draft job",
    description="The job reads as cancelled at once and no draft is saved; a request already "
    "sent to the model is not interrupted, but no further one is made.",
    dependencies=[Depends(require_permission("ai.use"))],
)
async def cancel_job(
    project_id: str, job_id: str, svc: ProjectServiceDep, current_user: CurrentUserDep
) -> JobResponse:
    root = _project_root(svc, project_id)
    job = await asyncio.to_thread(_visible_job, root, project_id, job_id, current_user)
    if job.status != "running":
        return job
    return await asyncio.to_thread(_jobs.cancel, root, job_id) or job
