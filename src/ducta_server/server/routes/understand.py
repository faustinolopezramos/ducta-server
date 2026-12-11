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


UNDERSTAND (ADR 0003): profiles, discovery, the data dictionary and the semantic model.

Permissions:

* ``understand.read``: profiles, relationships, the dictionary and the definitions;
* ``understand.run``: profile datasets and run discovery (reads data, read-only);
* ``semantic.write``: propose definitions and relationships, export approved ones;
* ``semantic.approve``: approve or reject revisions, confirm or reject relationships,
  deprecate definitions — never a revision one wrote oneself, unless an admin;
* ``ai.use`` as well, to ask a model for suggestions, which are stored as
  ``suggested`` and are not official until someone approves them.

Rows of a protected environment's data take ``data.read.protected``, as everywhere.
"""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path
from typing import Any, Dict, Iterator, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from loguru import logger
from pydantic import BaseModel, Field

from ducta_server.server.db.stores.source_store import SourceStore
from ducta_server.server.db.stores.understand_store import UnderstandStore
from ducta_server.server.dependencies import CurrentUserDep, WorkspaceManagerDep, require_permission
from ducta_server.server.exceptions import http_error_on
from ducta_server.server.utils.validators import validate_environment_name
from ducta_server.understand import (
    dictionary,
    discovery,
    export,
    profiles,
    reader,
    semantic,
    suggest,
)
from ducta_server.understand.errors import UnderstandError

router = APIRouter(prefix="/projects", tags=["Understand"])

READ = [Depends(require_permission("understand.read"))]
RUN = [Depends(require_permission("understand.run"))]
WRITE = [Depends(require_permission("semantic.write"))]
APPROVE = [Depends(require_permission("semantic.approve"))]
SUGGEST = [Depends(require_permission("understand.run")), Depends(require_permission("ai.use"))]
_store = UnderstandStore()
_sources = SourceStore()


# ── models ──────────────────────────────────────────────────────────────────


class DefinitionIn(BaseModel):
    kind: Literal["column", "entity", "dimension", "metric", "kpi", "rule", "synonym", "context"]
    name: str = Field(min_length=1, max_length=200)
    body: Dict[str, Any] = Field(default_factory=dict)
    reason: Optional[str] = Field(default=None, max_length=2000)


class RevisionIn(BaseModel):
    body: Dict[str, Any]
    reason: Optional[str] = Field(default=None, max_length=2000)


class DecisionIn(BaseModel):
    note: Optional[str] = Field(default=None, max_length=2000)


class RelationshipIn(BaseModel):
    from_dataset: str = Field(min_length=1, max_length=300)
    from_column: str = Field(min_length=1, max_length=300)
    to_dataset: str = Field(min_length=1, max_length=300)
    to_column: str = Field(min_length=1, max_length=300)
    cardinality: Literal["many_to_one", "one_to_one", "many_to_many"] = "many_to_one"
    reason: Optional[str] = Field(default=None, max_length=2000)


class SuggestIn(BaseModel):
    datasets: Optional[List[str]] = Field(default=None, max_length=50)


# ── helpers ─────────────────────────────────────────────────────────────────


@contextlib.contextmanager
def _http() -> Iterator[None]:
    try:
        yield
    except UnderstandError as e:
        raise HTTPException(status_code=e.status, detail=e.message) from e
    except semantic.InvalidBody as e:
        raise HTTPException(status_code=422, detail={"problems": e.problems}) from e


def _root(manager: Any, project_id: str) -> Path:
    return Path(manager.require_project(project_id).root)


def _env(env: str) -> str:
    with http_error_on(400):
        validate_environment_name(env)
    return env


def _catalog(root: Path) -> Dict[str, Any]:
    from ducta_server.connect import importer

    try:
        return dict(importer.store_for(root).project().catalog)
    except Exception as e:  # noqa: BLE001 — an invalid project says why
        raise HTTPException(status_code=422, detail=f"The project does not load: {e}") from e


def _pii(entry: Any) -> List[str]:
    metadata = dictionary._attr(entry, "metadata", {}) or {}
    return [str(c) for c in metadata.get("pii") or []]


def _can_read_rows(user: Any, env: str, root: Path) -> None:
    from ducta_server.server.services.data_access import check_can_read_rows

    check_can_read_rows(user, env, root)


def _is_admin(user: Any) -> bool:
    return "*" in user.permissions


def _columns_of(stored: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, str]]:
    return {
        dataset: {c["name"]: c.get("kind", "") for c in p["profile"].get("columns", [])}
        for dataset, p in stored.items()
    }


def _metrics(
    objects: List[Dict[str, Any]], skip: Optional[str] = None
) -> Dict[str, Dict[str, Any]]:
    return {
        o["name"]: (o["current"] or {}).get("body", {})
        for o in objects
        if o["kind"] == "metric" and o["id"] != skip and o["state"] != "deprecated"
    }


async def _check(
    project_id: str,
    env: str,
    kind: str,
    name: str,
    body: Dict[str, Any],
    skip: Optional[str] = None,
) -> Dict[str, Any]:
    parsed = semantic.parse_body(kind, body)
    stored = await _store.latest_profiles(project_id, env)
    objects = await _store.objects(project_id)
    if kind == "synonym":
        known = {o["name"] for o in objects}
        missing = [t for t in parsed["targets"] if t not in known]
        if missing:
            raise semantic.InvalidBody([f"targets: no definition named {', '.join(missing)}"])
    found = semantic.problems(kind, parsed, _columns_of(stored), _metrics(objects, skip), name)
    if found:
        raise semantic.InvalidBody(found)
    return parsed


async def _refresh_stale(project_id: str, env: str) -> None:
    """An approved definition naming a column that no longer exists becomes ``stale``;
    one that fits again becomes ``active``. Nothing is deleted."""
    stored = await _store.latest_profiles(project_id, env)
    columns = _columns_of(stored)
    objects = await _store.objects(project_id)
    metrics = _metrics(objects)
    for o in objects:
        if not o.get("approved") or o["state"] == "deprecated":
            continue
        body = o["approved"]["body"]
        dataset = body.get("dataset")
        if dataset and dataset not in columns:
            continue  # not profiled here: no evidence either way
        try:
            broken = bool(semantic.problems(o["kind"], body, columns, metrics, o["name"]))
        except semantic.InvalidBody:
            broken = True
        state = "stale" if broken else "active"
        if state != o["state"]:
            await _store.set_state(project_id, o["id"], state)


# ── datasets and profiles ───────────────────────────────────────────────────


@router.get(
    "/{project_id}/understand/datasets",
    dependencies=READ,
    summary="Datasets and their last profile",
)
async def list_datasets(
    project_id: str, manager: WorkspaceManagerDep, env: str = "dev"
) -> List[Dict[str, Any]]:
    root = _root(manager, project_id)
    catalog = _catalog(root)
    with _http():
        stored = await _store.latest_profiles(project_id, _env(env))

    def describe(name: str, entry: Any) -> Dict[str, Any]:
        item: Dict[str, Any] = {
            "name": name,
            "description": dictionary._attr(entry, "description") or "",
            "format": str(dictionary._attr(entry, "format") or ""),
            "readable": True,
            "reason": None,
            "profile": None,
        }
        fingerprint = None
        try:
            fingerprint = reader.locate(root, env, name).fingerprint()
        except UnderstandError as e:
            item.update(readable=False, reason=e.message)
        last = stored.get(name)
        if last:
            p = last["profile"]
            item["profile"] = {
                "id": last["id"],
                "created_at": last["created_at"],
                "rows": p.get("row_count"),
                "columns": p.get("column_count"),
                "anomalies": sum(len(c.get("anomalies", [])) for c in p.get("columns", [])),
                "current": fingerprint is not None and fingerprint == last["fingerprint"],
            }
        return item

    return await asyncio.to_thread(lambda: [describe(n, e) for n, e in catalog.items()])


@router.post(
    "/{project_id}/understand/datasets/{dataset}/profile",
    dependencies=RUN,
    summary="Profile a dataset",
)
async def profile_dataset(
    project_id: str,
    dataset: str,
    manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
    env: str = "dev",
    sample_rows: int = Query(default=reader.DEFAULT_SAMPLE_ROWS, ge=1000, le=1_000_000),
    force: bool = Query(
        default=False, description="Profile again even if the data has not changed"
    ),
) -> Dict[str, Any]:
    root = _root(manager, project_id)
    _env(env)
    _can_read_rows(current_user, env, root)
    catalog = _catalog(root)
    if dataset not in catalog:
        raise HTTPException(status_code=404, detail=f"No dataset '{dataset}' in this project.")
    with _http():
        files = await asyncio.to_thread(reader.locate, root, env, dataset)
        last = await _store.latest_profile(project_id, dataset, env)
        if last and not force and last["fingerprint"] == files.fingerprint():
            return {**last, "reused": True}
        pii = set(_pii(catalog[dataset])) | semantic.approved_pii(
            await _store.objects(project_id)
        ).get(dataset, set())
        measured = await asyncio.to_thread(
            profiles.measure, root, env, dataset, pii=sorted(pii),
            sample_rows=sample_rows, files=files,
        )  # fmt: skip
        stored = await _store.add_profile(project_id, dataset, env, measured, current_user.username)
        await _refresh_stale(project_id, env)
    logger.info(
        "UNDERSTAND profiled {} ({} rows) in project {}", dataset, measured["row_count"], project_id
    )
    return {**stored, "reused": False}


@router.get(
    "/{project_id}/understand/datasets/{dataset}/profile",
    dependencies=READ,
    summary="A dataset's profile",
)
async def get_profile(
    project_id: str,
    dataset: str,
    manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
    env: str = "dev",
    version: Optional[str] = Query(default=None, description="A profile id from the history"),
) -> Dict[str, Any]:
    root = _root(manager, project_id)
    _env(env)
    _can_read_rows(current_user, env, root)
    with _http():
        found = (
            await _store.profile(project_id, version)
            if version
            else await _store.latest_profile(project_id, dataset, env)
        )
    if not found or found["dataset"] != dataset:
        raise HTTPException(
            status_code=404, detail=f"'{dataset}' has not been profiled in '{env}'."
        )
    with _http():
        # A column approved as personal data after this profile was measured: hide it now.
        approved = semantic.approved_pii(await _store.objects(project_id)).get(dataset, set())
    profiles.hide(found["profile"], approved)
    return found


@router.get(
    "/{project_id}/understand/datasets/{dataset}/profiles",
    dependencies=READ,
    summary="Profile history",
)
async def profile_history(
    project_id: str, dataset: str, manager: WorkspaceManagerDep, env: str = "dev"
) -> List[Dict[str, Any]]:
    _root(manager, project_id)
    with _http():
        return await _store.history(project_id, dataset, _env(env))


# ── discovery and relationships ─────────────────────────────────────────────


@router.post(
    "/{project_id}/understand/discover", dependencies=RUN, summary="Find keys and relationships"
)
async def discover(
    project_id: str, manager: WorkspaceManagerDep, current_user: CurrentUserDep, env: str = "dev"
) -> Dict[str, Any]:
    root = _root(manager, project_id)
    _env(env)
    _can_read_rows(current_user, env, root)
    with _http():
        stored = await _store.latest_profiles(project_id, env)
        if not stored:
            raise HTTPException(status_code=409, detail="Profile some datasets first.")
        declared = discovery.declared_from_sources(await _sources.list(project_id))
        found = await asyncio.to_thread(
            discovery.discover, root, env, {d: p["profile"] for d, p in stored.items()}, declared
        )
        by_database = [r for r in found["relationships"] if r.get("declared")]
        inferred = [r for r in found["relationships"] if not r.get("declared")]
        found["relationships"] = [
            *await _store.suggest_relationships(
                project_id, by_database, origin="database", created_by=current_user.username
            ),
            *await _store.suggest_relationships(
                project_id, inferred, origin="discovery", created_by=current_user.username
            ),
        ]
    return found


@router.get("/{project_id}/understand/relationships", dependencies=READ, summary="Relationships")
async def list_relationships(
    project_id: str, manager: WorkspaceManagerDep,
    status: Optional[Literal["suggested", "confirmed", "rejected"]] = None,
) -> List[Dict[str, Any]]:  # fmt: skip
    _root(manager, project_id)
    with _http():
        return await _store.relationships(project_id, status)


@router.post(
    "/{project_id}/understand/relationships",
    dependencies=WRITE,
    status_code=201,
    summary="Propose a relationship",
)
async def add_relationship(
    project_id: str,
    body: RelationshipIn,
    manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
    env: str = "dev",
) -> Dict[str, Any]:
    _root(manager, project_id)
    with _http():
        columns = _columns_of(await _store.latest_profiles(project_id, _env(env)))
        for d, c in ((body.from_dataset, body.from_column), (body.to_dataset, body.to_column)):
            if c not in columns.get(d, {}):
                raise semantic.InvalidBody([f"'{d}' has no profiled column '{c}'"])
        evidence = [
            f"proposed by {current_user.username}" + (f": {body.reason}" if body.reason else "")
        ]
        (made,) = await _store.suggest_relationships(
            project_id,
            [{**body.model_dump(exclude={"reason"}), "confidence": None, "evidence": evidence}],
            origin="user",
            created_by=current_user.username,
        )
    return made


async def _decide_relationship(
    project_id: str, rid: str, status: str, note: Optional[str], user: Any
) -> Dict[str, Any]:
    with _http():
        return await _store.decide_relationship(project_id, rid, status, user.username, note)


@router.post(
    "/{project_id}/understand/relationships/{rid}/confirm",
    dependencies=APPROVE,
    summary="Confirm a relationship",
)
async def confirm_relationship(
    project_id: str,
    rid: str,
    manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
    body: Optional[DecisionIn] = None,
) -> Dict[str, Any]:
    _root(manager, project_id)
    return await _decide_relationship(
        project_id, rid, "confirmed", body.note if body else None, current_user
    )


@router.post(
    "/{project_id}/understand/relationships/{rid}/reject",
    dependencies=APPROVE,
    summary="Reject a relationship",
)
async def reject_relationship(
    project_id: str,
    rid: str,
    manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
    body: Optional[DecisionIn] = None,
) -> Dict[str, Any]:
    _root(manager, project_id)
    return await _decide_relationship(
        project_id, rid, "rejected", body.note if body else None, current_user
    )


# ── dictionary ──────────────────────────────────────────────────────────────


@router.get("/{project_id}/understand/dictionary", dependencies=READ, summary="The data dictionary")
async def get_dictionary(
    project_id: str, manager: WorkspaceManagerDep, current_user: CurrentUserDep,
    env: str = "dev", format: Literal["json", "csv", "md"] = "json",
) -> Any:  # fmt: skip
    root = _root(manager, project_id)
    _env(env)
    _can_read_rows(current_user, env, root)
    catalog = _catalog(root)
    with _http():
        stored = await _store.latest_profiles(project_id, env)
        objects = await _store.objects(project_id)
        links = await _store.relationships(project_id, "confirmed")
    rows = dictionary.build(catalog, stored, objects, links)
    if not current_user.has_permission("data.read.pii"):
        for row in rows:
            if row["classification"] == "pii":
                row["examples"] = [dictionary.HIDDEN]
    if format == "csv":
        return PlainTextResponse(dictionary.to_csv(rows), media_type="text/csv")
    if format == "md":
        return PlainTextResponse(
            dictionary.to_markdown(rows, f"Data dictionary — {project_id}"),
            media_type="text/markdown",
        )
    return {"env": env, "rows": rows}


# ── the semantic model ──────────────────────────────────────────────────────


@router.get("/{project_id}/semantic", dependencies=READ, summary="Definitions and ambiguous terms")
async def list_definitions(
    project_id: str, manager: WorkspaceManagerDep,
    kind: Optional[Literal["column", "entity", "dimension", "metric", "kpi", "rule", "synonym", "context"]] = None,
) -> Dict[str, Any]:  # fmt: skip
    _root(manager, project_id)
    with _http():
        objects = await _store.objects(project_id)
    official = [
        {"kind": o["kind"], "name": o["name"], "body": o["approved"]["body"]}
        for o in objects
        if o.get("approved") and o["state"] != "deprecated"
    ]
    drafts = [
        {"kind": o["kind"], "name": o["name"], "body": o["current"]["body"]}
        for o in objects
        if o.get("current") and o["state"] != "deprecated"
    ]
    return {
        "objects": [o for o in objects if kind is None or o["kind"] == kind],
        "ambiguous": semantic.ambiguous(official),
        "ambiguous_with_drafts": semantic.ambiguous(drafts),
    }


@router.get(
    "/{project_id}/semantic/{object_id}",
    dependencies=READ,
    summary="A definition and its revisions",
)
async def get_definition(
    project_id: str, object_id: str, manager: WorkspaceManagerDep
) -> Dict[str, Any]:
    _root(manager, project_id)
    with _http():
        return await _store.get_object(project_id, object_id)


@router.post(
    "/{project_id}/semantic",
    dependencies=WRITE,
    status_code=201,
    summary="Propose a definition (a draft)",
)
async def create_definition(
    project_id: str,
    body: DefinitionIn,
    manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
    env: str = "dev",
) -> Dict[str, Any]:
    _root(manager, project_id)
    with _http():
        parsed = await _check(project_id, _env(env), body.kind, body.name, body.body)
        return await _store.create_object(
            project_id, kind=body.kind, name=body.name, body=parsed, status="draft", origin="user",
            author_id=current_user.id, author_name=current_user.username, reason=body.reason,
        )  # fmt: skip


@router.put(
    "/{project_id}/semantic/{object_id}", dependencies=WRITE, summary="A new revision (a draft)"
)
async def revise_definition(
    project_id: str,
    object_id: str,
    body: RevisionIn,
    manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
    env: str = "dev",
) -> Dict[str, Any]:
    _root(manager, project_id)
    with _http():
        current = await _store.get_object(project_id, object_id)
        parsed = await _check(
            project_id, _env(env), current["kind"], current["name"], body.body, skip=object_id
        )
        return await _store.add_revision(
            project_id, object_id, body=parsed, status="draft", origin="user",
            author_id=current_user.id, author_name=current_user.username, reason=body.reason,
        )  # fmt: skip


async def _decide(
    project_id: str, object_id: str, number: int, approve: bool, note: Optional[str], user: Any
) -> Dict[str, Any]:
    with _http():
        return await _store.decide_revision(
            project_id, object_id, number, approve=approve, decider_id=user.id,
            decider_name=user.username, decider_is_admin=_is_admin(user), note=note,
        )  # fmt: skip


@router.post(
    "/{project_id}/semantic/{object_id}/revisions/{number}/approve",
    dependencies=APPROVE,
    summary="Approve a revision",
)
async def approve_revision(
    project_id: str, object_id: str, number: int, manager: WorkspaceManagerDep, current_user: CurrentUserDep,
    body: Optional[DecisionIn] = None,
) -> Dict[str, Any]:  # fmt: skip
    _root(manager, project_id)
    return await _decide(
        project_id, object_id, number, True, body.note if body else None, current_user
    )


@router.post(
    "/{project_id}/semantic/{object_id}/revisions/{number}/reject",
    dependencies=APPROVE,
    summary="Reject a revision",
)
async def reject_revision(
    project_id: str, object_id: str, number: int, manager: WorkspaceManagerDep, current_user: CurrentUserDep,
    body: Optional[DecisionIn] = None,
) -> Dict[str, Any]:  # fmt: skip
    _root(manager, project_id)
    return await _decide(
        project_id, object_id, number, False, body.note if body else None, current_user
    )


@router.post(
    "/{project_id}/semantic/{object_id}/deprecate",
    dependencies=APPROVE,
    summary="Retire a definition",
)
async def deprecate_definition(
    project_id: str, object_id: str, manager: WorkspaceManagerDep
) -> Dict[str, Any]:
    _root(manager, project_id)
    with _http():
        return await _store.set_state(project_id, object_id, "deprecated")


# ── review, AI suggestions, export ──────────────────────────────────────────


@router.get(
    "/{project_id}/understand/review",
    dependencies=READ,
    summary="Everything waiting for a decision",
)
async def review(project_id: str, manager: WorkspaceManagerDep) -> Dict[str, Any]:
    _root(manager, project_id)
    with _http():
        objects = await _store.objects(project_id)
        links = await _store.relationships(project_id, "suggested")
    pending = [
        o for o in objects
        if o.get("current") and o["current"]["status"] in ("draft", "suggested") and o["state"] != "deprecated"
    ]  # fmt: skip
    return {"definitions": pending, "relationships": links}


@router.post(
    "/{project_id}/understand/suggest",
    dependencies=SUGGEST,
    summary="Ask the AI model for suggestions",
)
async def ask_for_suggestions(
    project_id: str, manager: WorkspaceManagerDep, current_user: CurrentUserDep,
    body: Optional[SuggestIn] = None, env: str = "dev",
) -> Dict[str, Any]:  # fmt: skip
    from ducta_server.ai.errors import AIError

    root = _root(manager, project_id)
    _env(env)
    catalog = _catalog(root)
    with _http():
        stored = await _store.latest_profiles(project_id, env)
        wanted = set(body.datasets) if body and body.datasets else set(stored)
        chosen = {d: p["profile"] for d, p in stored.items() if d in wanted}
        if not chosen:
            raise HTTPException(
                status_code=409, detail="Profile the datasets first: the model only sees profiles."
            )
        objects = await _store.objects(project_id)
        links = await _store.relationships(project_id)
    roles = {d: discovery.roles_of(p) for d, p in chosen.items()}
    seen = suggest.facts(
        catalog, chosen, roles, [r for r in links if r["status"] != "rejected"], objects
    )
    try:
        provider, provider_name = suggest.provider_for(root)
        answer, model = await asyncio.to_thread(suggest.ask, provider, seen)
    except AIError as e:
        raise HTTPException(status_code=getattr(e, "http_status", 502), detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(
            status_code=502, detail=f"The model's answer could not be used: {e}"
        ) from e
    definitions, relationships, dropped = suggest.check(
        answer, _columns_of(stored), _metrics(objects)
    )
    by_name = {(o["kind"], o["name"].lower()): o for o in objects}
    made: List[Dict[str, Any]] = []
    with _http():
        for kind, name, parsed in definitions:
            existing = by_name.get((kind, name.lower()))
            common: Dict[str, Any] = {
                "status": "suggested", "origin": "ai", "author_id": None,
                "author_name": f"AI ({model})", "provider": provider_name, "model": model,
                "reason": "suggested by the AI model",
            }  # fmt: skip
            if existing is None:
                made.append(
                    await _store.create_object(
                        project_id, kind=kind, name=name, body=parsed, **common
                    )
                )
            elif (existing.get("current") or {}).get("body") != parsed:
                made.append(
                    await _store.add_revision(project_id, existing["id"], body=parsed, **common)
                )
        links_made = await _store.suggest_relationships(
            project_id, relationships, origin="ai", created_by=current_user.username, model=model
        )
    logger.info("UNDERSTAND suggestions for project {}: {} definitions, {} relationships, {} dropped",
                project_id, len(made), len(links_made), len(dropped))  # fmt: skip
    return {
        "model": model,
        "definitions": made,
        "relationships": links_made,
        "dropped": dropped,
        "sent": seen,
    }


@router.post(
    "/{project_id}/semantic/export",
    dependencies=WRITE,
    summary="Write approved definitions to the project",
)
async def export_definitions(
    project_id: str, manager: WorkspaceManagerDep, current_user: CurrentUserDep,
    dry_run: bool = Query(default=True, description="Only say what would change"),
) -> Dict[str, Any]:  # fmt: skip
    from ducta_server.connect import importer

    root = _root(manager, project_id)
    catalog = _catalog(root)
    with _http():
        objects = await _store.objects(project_id)
    updates, changes, notes = export.plan(catalog, objects)
    if dry_run or not updates:
        return {"applied": False, "changes": changes, "notes": notes}
    store = importer.store_for(root)
    try:
        await asyncio.to_thread(
            store.update_datasets,
            updates,
            f"understand: approved definitions by {current_user.username}",
        )
    except Exception as e:  # noqa: BLE001 — Ducta's validation says what is wrong
        detail = getattr(e, "detail", None) or str(e)
        raise HTTPException(status_code=422, detail=detail) from e
    return {"applied": True, "changes": changes, "notes": notes}
