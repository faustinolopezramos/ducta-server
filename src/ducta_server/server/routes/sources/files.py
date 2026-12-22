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

A project's sources, and files brought in by upload: preview, discard, import.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from loguru import logger

from ducta_server.connect import engine_choice, files, importer
from ducta_server.connect.errors import CONNECT_ERRORS, ConnectError, message_of
from ducta_server.server.dependencies import CurrentUserDep, WorkspaceManagerDep
from ducta_server.server.routes._project_deps import DatasetServiceDep
from ducta_server.server.routes.sources.common import (
    _IMPORTING,
    READ,
    WRITE,
    Duplicate,
    FileOptions,
    ImportFileIn,
    SourceOut,
    UploadOut,
    _options,
    _out,
    _project_root,
    _purge_old_uploads,
    _store,
    _upload_dir,
    _upload_meta,
    _usage,
)
from ducta_server.timeutil import utc_iso

router = APIRouter(prefix="/projects", tags=["Sources"])


@router.get(
    "/{project_id}/sources",
    response_model=List[SourceOut],
    summary="The project's data sources",
    dependencies=READ,
)
async def list_sources(
    project_id: str, manager: WorkspaceManagerDep, datasets_svc: DatasetServiceDep
) -> List[SourceOut]:
    _project_root(manager, project_id)
    sources = await _store.list(project_id)
    usage = await _usage(datasets_svc, project_id) if sources else {}
    return [_out(s, usage) for s in sources]


@router.post(
    "/{project_id}/sources/uploads",
    response_model=UploadOut,
    status_code=201,
    summary="Upload a CSV or Excel file (the raw bytes as the body) and preview it",
    dependencies=WRITE,
)
async def upload_file(
    project_id: str,
    request: Request,
    manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
    filename: str = Query(..., max_length=200),
) -> UploadOut:
    root = _project_root(manager, project_id)
    name = files.clean_filename(filename)
    kind: Literal["csv", "xlsx", "xls"] = files.kind_for(name)  # type: ignore[assignment]
    limit = files.max_upload_bytes()
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(status_code=413, detail=_too_large(limit))
    _purge_old_uploads(root)
    upload_id = uuid.uuid4().hex
    directory = root / importer.UPLOADS_DIR / upload_id
    directory.mkdir(parents=True)
    target = directory / f"original{Path(name).suffix.lower()}"
    size = 0
    digest = hashlib.sha256()
    try:
        with target.open("wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise HTTPException(status_code=413, detail=_too_large(limit))
                digest.update(chunk)
                out.write(chunk)
        files.check_content(target, kind)
        preview = await asyncio.to_thread(files.preview, target, _reader(kind), {})
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    sha256 = digest.hexdigest()
    meta = {"filename": name, "kind": kind, "size": size, "owner_id": current_user.id,
            "sha256": sha256, "uploaded_at": utc_iso()}  # fmt: skip
    (directory / "upload.json").write_text(json.dumps(meta), encoding="utf-8")
    logger.info("CONNECT upload {} ({}, {} bytes) to project {}", upload_id, kind, size, project_id)
    return UploadOut(
        upload_id=upload_id, filename=name, kind=kind, size=size, preview=preview,
        duplicate_of=await _duplicate_of(project_id, sha256),
    )  # fmt: skip


async def _duplicate_of(project_id: str, sha256: Optional[str]) -> Optional[Duplicate]:
    """A file source of the project imported from the same bytes."""
    if not sha256:
        return None
    sources = await _store.list(project_id)
    for source in sources:
        config = source.get("config") or {}
        same = config.get("sha256") == sha256
        if same and source["kind"] == "file" and source["status"] == "ready":
            return Duplicate(id=source["id"], name=source["name"])
    return None


def _reader(kind: str) -> str:
    return "csv" if kind == "csv" else kind


def _too_large(limit: int) -> str:
    return f"The file is larger than {limit // files.MB} MB, the most accepted here."


@router.get(
    "/{project_id}/sources/uploads/{upload_id}/preview",
    summary="Preview an upload again with other options (sheet, header, separator…)",
    dependencies=WRITE,
)
async def preview_upload(
    project_id: str,
    upload_id: str,
    manager: WorkspaceManagerDep,
    encoding: Optional[str] = Query(default=None, max_length=40),
    delimiter: Optional[str] = Query(default=None, max_length=2),
    header: Optional[bool] = None,
    decimal: Optional[Literal[".", ","]] = None,
    sheet: Optional[str] = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=500),
) -> Dict[str, Any]:
    root = _project_root(manager, project_id)
    directory = _upload_dir(root, upload_id)
    meta = _upload_meta(directory)
    options = _options(FileOptions(encoding=encoding, delimiter=delimiter, header=header,
                                   decimal=decimal, sheet=sheet))  # fmt: skip
    original = next(directory.glob("original.*"))
    preview = await asyncio.to_thread(files.preview, original, meta["kind"], options, limit)
    duplicate = await _duplicate_of(project_id, meta.get("sha256"))
    return {"upload_id": upload_id, "filename": meta["filename"], "kind": meta["kind"],
            "size": meta["size"], "preview": preview,
            "duplicate_of": duplicate.model_dump() if duplicate else None}  # fmt: skip


@router.delete(
    "/{project_id}/sources/uploads/{upload_id}",
    status_code=204,
    summary="Discard an upload",
    dependencies=WRITE,
)
async def discard_upload(project_id: str, upload_id: str, manager: WorkspaceManagerDep) -> None:
    root = _project_root(manager, project_id)
    shutil.rmtree(_upload_dir(root, upload_id), ignore_errors=True)


@router.post(
    "/{project_id}/sources/uploads/{upload_id}/import",
    response_model=SourceOut,
    status_code=202,
    summary="Add the upload as a source and import it into the project",
    dependencies=WRITE,
)
async def import_upload(
    project_id: str,
    upload_id: str,
    body: ImportFileIn,
    background: BackgroundTasks,
    manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
) -> SourceOut:
    root = _project_root(manager, project_id)
    directory = _upload_dir(root, upload_id)
    meta = _upload_meta(directory)
    options = _options(body.options)
    config: Dict[str, Any] = {
        "filename": meta["filename"],
        "format": meta["kind"],
        "size": meta["size"],
        "options": options,
    }
    if meta.get("sha256"):
        config["sha256"] = meta["sha256"]
    if body.temporary_days:
        expires = datetime.now(timezone.utc) + timedelta(days=body.temporary_days)
        config["expires_at"] = expires.isoformat().replace("+00:00", "Z")
    if body.replace:
        # The same source, the same dataset: its data is imported again from this file.
        previous = await _store.get(project_id, body.replace)
        if previous["kind"] != "file":
            raise HTTPException(status_code=400, detail="Only a file source can be replaced")
        if previous["status"] == "importing":
            raise ConnectError("The source is importing: wait for it to finish.", status=409)
        slug = previous["slug"]
        source = await _store.update(
            project_id, previous["id"], name=body.name.strip(),
            description=body.description, status="importing", config=config,
        )  # fmt: skip
    else:
        slug = importer.slugify(body.name, await _store.slugs(project_id))
        source = await _store.create(
            project_id,
            name=body.name.strip(),
            slug=slug,
            kind="file",
            description=body.description,
            owner_id=current_user.id,
            owner_name=current_user.username,
            status="importing",
            config=config,
        )
    # An upload close to expiring must not be purged while it is imported.
    (directory / _IMPORTING).touch()
    background.add_task(
        _run_file_import, root, project_id, source["id"], directory, meta["kind"], options,
        slug, body.description, current_user.username, body.skip_invalid_rows,
    )  # fmt: skip
    return _out(source)


async def _run_file_import(
    root: Path, project_id: str, source_id: str, directory: Path, kind: str,
    options: Dict[str, Any], slug: str, description: Optional[str], owner: str, skip: bool,
) -> None:  # fmt: skip
    original = next(directory.glob("original.*"))
    try:
        result = await asyncio.to_thread(
            importer.import_file, root, original, kind, options, slug=slug,
            description=description, owner=owner, skip_invalid=skip,
        )  # fmt: skip
    except CONNECT_ERRORS as e:
        await _store.update(
            project_id, source_id, status="failed", details={"last_error": message_of(e)}
        )
        return
    except Exception as e:  # noqa: BLE001 — recorded on the source; the request already returned
        logger.exception("CONNECT import of source {} failed", source_id)
        await _store.update(
            project_id, source_id, status="failed",
            details={"last_error": f"The import failed unexpectedly: {type(e).__name__}"},
        )  # fmt: skip
        return
    finally:
        # Not imported: the upload stays and expires as usual; imported: removed below.
        (directory / _IMPORTING).unlink(missing_ok=True)
    shutil.rmtree(directory, ignore_errors=True)
    result["engine_chosen"] = await _choose_engine(root)
    await _store.update(project_id, source_id, status="ready", details=result)


async def _choose_engine(root: Path) -> Optional[str]:
    """After an import: pandas for a new project whose data fits."""
    try:
        return await asyncio.to_thread(engine_choice.apply_if_new, root)
    except Exception as e:  # noqa: BLE001 — advice only: the import already succeeded
        logger.warning("Engine choice after an import failed: {}", e)
        return None
