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

CONNECT: a project's data sources — upload a file or connect a database, preview it,
import it as a dataset of the project (``ducta_server.connect``).

Reading needs ``source.read``; anything that changes a source, or touches credentials,
needs ``source.write``. Uploads stream to the project's quarantine
(``.ducta/uploads/<id>/``) with a size limit enforced while the bytes arrive; they
expire after a day. Imports run after the response; the source's ``status`` follows them.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import re
import shutil
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Literal, Optional, cast

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from loguru import logger
from pydantic import BaseModel, Field

from ducta_server.connect import connectors, engine_choice, explore, files, importer
from ducta_server.connect.columns import labelled
from ducta_server.connect.database import DatabaseConnector, DatabaseSpec, check_database
from ducta_server.connect.errors import CONNECT_ERRORS, ConnectError, message_of, status_of
from ducta_server.connect.secrets import decrypt, encrypt
from ducta_server.server.config import get_settings
from ducta_server.server.db.stores.connection_store import ConnectionStore
from ducta_server.server.db.stores.source_store import SourceStore
from ducta_server.server.dependencies import CurrentUserDep, WorkspaceManagerDep, require_permission
from ducta_server.server.routes._project_deps import DatasetServiceDep

router = APIRouter(prefix="/projects", tags=["Sources"])

READ = [Depends(require_permission("source.read"))]
WRITE = [Depends(require_permission("source.write"))]
CONFIGURE = [
    Depends(require_permission("source.write")),
    Depends(require_permission("config.write")),
]
UPLOAD_TTL_SECONDS = 24 * 3600
_UPLOAD_ID = re.compile(r"^[0-9a-f]{32}$")
_store = SourceStore()
_connections = ConnectionStore()


# ── models ──────────────────────────────────────────────────────────────────


class UsedBy(BaseModel):
    dataset: str
    pipeline: Optional[str] = None
    node: str


class Duplicate(BaseModel):
    id: str
    name: str


class SourceOut(BaseModel):
    id: str
    connection_id: Optional[str] = Field(default=None, description="The connection it binds")
    scope: Dict[str, Any] = Field(
        default_factory=dict, description="What of it the project may read"
    )
    name: str
    slug: str
    kind: str
    description: Optional[str] = None
    owner: Optional[str] = Field(default=None, description="Who added it")
    status: str = Field(description="draft | connected | importing | ready | failed")
    config: Dict[str, Any] = Field(default_factory=dict, description="Never a credential")
    has_credentials: bool = False
    details: Dict[str, Any] = Field(default_factory=dict)
    used_by: List[UsedBy] = Field(
        default_factory=list, description="The nodes that read the datasets it brought in"
    )
    expires_at: Optional[str] = Field(
        default=None, description="A temporary source: when it may be cleaned up"
    )
    created_at: datetime
    updated_at: datetime


class UploadOut(BaseModel):
    upload_id: str
    filename: str
    kind: Literal["csv", "xlsx", "xls"]
    size: int
    preview: Dict[str, Any]
    duplicate_of: Optional[Duplicate] = Field(
        default=None, description="A file source of the project with the same content"
    )


class FileOptions(BaseModel):
    encoding: Optional[str] = Field(default=None, max_length=40)
    delimiter: Optional[str] = Field(default=None, max_length=2)
    header: Optional[bool] = None
    decimal: Optional[Literal[".", ","]] = None
    sheet: Optional[str] = Field(default=None, max_length=200)


class ImportFileIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=2000)
    options: FileOptions = Field(default_factory=FileOptions)
    skip_invalid_rows: bool = False
    replace: Optional[str] = Field(
        default=None, max_length=64, description="A file source to import into instead of a new one"
    )
    temporary_days: Optional[int] = Field(
        default=None, ge=1, le=90, description="Test data: offered for cleanup after these days"
    )


class DatabaseIn(BaseModel):
    kind: Literal["postgresql", "mysql", "sqlserver", "sqlite", "databricks"]
    host: Optional[str] = Field(default=None, max_length=255)
    port: Optional[int] = Field(default=None, ge=1, le=65535)
    database: Optional[str] = Field(default=None, max_length=128)
    username: Optional[str] = Field(default=None, max_length=128)
    password: Optional[str] = Field(default=None, max_length=1024)
    path: Optional[str] = Field(default=None, max_length=1024, description="SQLite file")
    http_path: Optional[str] = Field(
        default=None, max_length=256, description="Databricks SQL warehouse"
    )
    catalog: Optional[str] = Field(
        default=None, max_length=128, description="Databricks Unity Catalog catalog"
    )


class CreateDatabaseIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=2000)
    connection: DatabaseIn


class TableRef(BaseModel):
    schema_name: Optional[str] = Field(default=None, alias="schema", max_length=128)
    table: str = Field(min_length=1, max_length=256)

    model_config = {"populate_by_name": True}


class ImportTablesIn(BaseModel):
    tables: List[TableRef] = Field(min_length=1, max_length=50)


class ExploreIn(TableRef):
    rows: int = Field(default=explore.SAMPLE_ROWS, ge=1, le=100_000)
    refresh: bool = False


class EngineIn(BaseModel):
    engine: Literal["pandas", "spark"]


# ── helpers ─────────────────────────────────────────────────────────────────


@contextlib.contextmanager
def _http() -> Iterator[None]:
    try:
        yield
    except CONNECT_ERRORS as e:
        raise HTTPException(status_code=status_of(e), detail=message_of(e)) from e


def _project_root(manager: Any, project_id: str) -> Path:
    root = manager.require_project(project_id).root
    with _http():
        importer.store_for(root)
    return Path(root)


def _source_datasets(source: Dict[str, Any]) -> List[str]:
    """The datasets a source brought into the project."""
    details = source.get("details") or {}
    names = list(details.get("datasets") or [])
    for table in details.get("tables") or []:
        if isinstance(table, dict) and table.get("dataset"):
            names.append(table["dataset"])
    return list(dict.fromkeys(str(n) for n in names))


Usage = Dict[str, List[Dict[str, Any]]]


async def _usage(datasets_svc: Any, project_id: str) -> Usage:
    """Dataset → the nodes that read it, across the project's pipelines."""
    try:
        listing = await asyncio.to_thread(datasets_svc.list_for_project, project_id)
    except Exception as e:  # noqa: BLE001 — usage is advice; the sources still list
        logger.warning("Could not tell which nodes read the sources of {}: {}", project_id, e)
        return {}
    return {
        d.name: [{"pipeline": c.pipeline, "node": c.node} for c in d.consumers]
        for d in listing.datasets
        if d.consumers
    }


def _out(source: Dict[str, Any], usage: Optional[Usage] = None) -> SourceOut:
    used = [
        UsedBy(dataset=name, **reader)
        for name in _source_datasets(source)
        for reader in (usage or {}).get(name, [])
    ]
    expires = (source.get("config") or {}).get("expires_at")
    return SourceOut(
        owner=source.get("owner_name"), used_by=used, expires_at=expires, **labelled(source)
    )


def _allow_keychain() -> bool:
    return not get_settings().requires_strong_credentials()


def _upload_dir(root: Path, upload_id: str) -> Path:
    if not _UPLOAD_ID.match(upload_id):
        raise HTTPException(status_code=404, detail="No such upload")
    directory = root / importer.UPLOADS_DIR / upload_id
    if not (directory / "upload.json").is_file():
        raise HTTPException(status_code=404, detail="No such upload (it may have expired)")
    return directory


def _upload_meta(directory: Path) -> Dict[str, Any]:
    meta: Dict[str, Any] = json.loads((directory / "upload.json").read_text(encoding="utf-8"))
    return meta


#: In an upload's folder while it is being imported: the purge leaves it alone.
_IMPORTING = "importing"


def _purge_old_uploads(root: Path) -> None:
    base = root / importer.UPLOADS_DIR
    if not base.is_dir():
        return
    cutoff = time.time() - UPLOAD_TTL_SECONDS
    for directory in base.iterdir():
        if (
            directory.is_dir()
            and directory.stat().st_mtime < cutoff
            and not (directory / _IMPORTING).exists()
        ):
            shutil.rmtree(directory, ignore_errors=True)


def _options(options: FileOptions) -> Dict[str, Any]:
    return options.model_dump(exclude_none=True)


def in_scope(scope: Dict[str, Any], schema: Optional[str], table: Optional[str] = None) -> bool:
    """Whether *schema*.*table* is inside a binding's scope (an empty scope: everything).
    ``{"schemas": [...]}`` allows whole schemas; ``{"tables": ["schema.table", "table"]}``
    single tables."""
    schemas = scope.get("schemas") or []
    tables = scope.get("tables") or []
    if not schemas and not tables:
        return True
    if schema and schema in schemas:
        return True
    if table is None:
        return bool(schema) and any(str(t).split(".")[0] == schema for t in tables if "." in str(t))
    names = {f"{schema}.{table}" if schema else table, table if not schema else f"{schema}.{table}"}
    return any(str(t) in names or (not schema and str(t) == table) for t in tables)


async def _connector(
    root: Path,
    project_id: str,
    source_id: str,
    user: Any = None,
    *,
    action: Optional[str] = None,
    schema: Optional[str] = None,
    table: Optional[str] = None,
) -> DatabaseConnector:
    """The source's connector, after its layers: the binding is active, the
    connection registered, the object in the binding's scope; with the shared credential,
    or the person's own for a per-user connection. A read named by *action* is logged."""
    source = await _store.get(project_id, source_id)
    if source["kind"] == "file":
        raise HTTPException(status_code=400, detail="This source is a file, not a database")
    if source.get("connection_id"):
        conn = await _connections.get(source["connection_id"])
        if conn["status"] != "registered":
            raise ConnectError(f"The connection '{conn['name']}' is {conn['status']}.", status=409)
        if table is not None and not in_scope(source.get("scope") or {}, schema, table):
            raise ConnectError(
                f"'{table}' is outside what this project may read of the connection.", status=403
            )
        secret = await _connections.credential(conn["id"], getattr(user, "id", None))
        if secret is None and conn["credential_mode"] == "per_user":
            raise ConnectError(
                "This connection uses each person's own credentials: add yours first.", status=409
            )
        config, kind = dict(conn["config"]), conn["kind"]
    else:
        secret = await _store.secret(project_id, source_id)
        config, kind = dict(source["config"]), source["kind"]
    values = decrypt(secret, allow_keychain=_allow_keychain()) if secret else {}
    if action:
        ref = ".".join(p for p in (schema, table) if p) or None
        await _connections.log(project_id=project_id, source_id=source_id,
                               connection_id=source.get("connection_id"), user=user, action=action, ref=ref)  # fmt: skip
    # Opening checks the configuration and resolves the host name: off the event loop.
    opened = await asyncio.to_thread(connectors.open_connector, kind, {**config, **values}, root)
    return cast(DatabaseConnector, opened)


def _drop_imported(root: Path, datasets: List[str]) -> None:
    """Take *datasets* out of the catalog and delete their files, when those files are
    where imports write (never anything else on disk)."""
    store = importer.store_for(root)
    catalog = store.project().catalog or {}
    base = importer.data_root(root, store).resolve()
    folders: List[Path] = []
    for name in datasets:
        entry = catalog.get(name)
        path = getattr(entry, "path", None) if entry is not None else None
        if not path or "://" in str(path):
            continue
        folder = (root / str(path)).resolve()
        if folder != base and base in folder.parents:
            folders.append(folder)
    with _http():
        try:
            store.remove_datasets(datasets, message="connect: source removed with its data")
        except Exception as e:  # noqa: BLE001 — refused by validation: say why, change nothing
            raise ConnectError(f"The data could not be removed: {e}", status=409) from e
    for folder in folders:
        shutil.rmtree(folder, ignore_errors=True)


# ── list ────────────────────────────────────────────────────────────────────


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
    with _http():
        sources = await _store.list(project_id)
    usage = await _usage(datasets_svc, project_id) if sources else {}
    return [_out(s, usage) for s in sources]


# ── files ───────────────────────────────────────────────────────────────────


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
    with _http():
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
        with _http():
            files.check_content(target, kind)
            preview = await asyncio.to_thread(files.preview, target, _reader(kind), {})
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    sha256 = digest.hexdigest()
    meta = {"filename": name, "kind": kind, "size": size, "owner_id": current_user.id,
            "sha256": sha256, "uploaded_at": datetime.now(timezone.utc).isoformat()}  # fmt: skip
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
    with _http():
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
    with _http():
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
    with _http():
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


# ── databases ───────────────────────────────────────────────────────────────


@router.post(
    "/{project_id}/sources/databases/test",
    summary="Test a database connection without saving it",
    dependencies=WRITE,
)
async def test_database(
    project_id: str, body: DatabaseIn, manager: WorkspaceManagerDep
) -> Dict[str, Any]:
    root = _project_root(manager, project_id)
    with _http():
        spec = DatabaseSpec(**body.model_dump())
        connector = DatabaseConnector(await asyncio.to_thread(check_database, spec, root))
        try:
            return await asyncio.to_thread(connector.test)
        finally:
            connector.close()


@router.post(
    "/{project_id}/sources/databases",
    response_model=SourceOut,
    status_code=201,
    summary="Add a database as a source (tested first; credentials stored encrypted)",
    dependencies=WRITE,
)
async def create_database(
    project_id: str,
    body: CreateDatabaseIn,
    manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
) -> SourceOut:
    root = _project_root(manager, project_id)
    with _http():
        spec = await asyncio.to_thread(
            check_database, DatabaseSpec(**body.connection.model_dump()), root
        )
        connector = DatabaseConnector(spec)
        try:
            tested = await asyncio.to_thread(connector.test)
        finally:
            connector.close()
        secret = None
        if spec.password:
            secret = encrypt({"password": spec.password}, allow_keychain=_allow_keychain())
        config = spec.public()
        if spec.kind == "sqlite":
            config["path"] = str(Path(str(spec.path)).relative_to(root.resolve()))
        # The shortcut: a personal connection, its credential, and the
        # project's binding to it, in one step.
        conn = await _connections.create(name=body.name, kind=spec.kind, scope="personal",
                                         owner=current_user, config=config,
                                         last_test={"ok": True, "server_version": tested.get("server_version")})  # fmt: skip
        await _connections.add_credential(conn["id"], secret)
        source = await _store.create(
            project_id,
            name=body.name.strip(),
            slug=importer.slugify(body.name, await _store.slugs(project_id)),
            kind=spec.kind,
            description=body.description,
            owner_id=current_user.id,
            owner_name=current_user.username,
            status="connected",
            config=config,
            details={"server_version": tested.get("server_version")},
            connection_id=conn["id"],
        )
    return _out(source)


@router.get("/{project_id}/sources/{source_id}/schemas", dependencies=READ, summary="Schemas")
async def list_schemas(
    project_id: str, source_id: str, manager: WorkspaceManagerDep, current_user: CurrentUserDep
) -> List[str]:
    root = _project_root(manager, project_id)
    with _http():
        scope = (await _store.get(project_id, source_id)).get("scope") or {}
        connector = await _connector(root, project_id, source_id, current_user, action="browse")
        try:
            names = await asyncio.to_thread(connector.list_schemas)
        finally:
            connector.close()
    return [n for n in names if in_scope(scope, n)]


@router.get("/{project_id}/sources/{source_id}/tables", dependencies=READ, summary="Tables")
async def list_tables(
    project_id: str,
    source_id: str,
    manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
    schema: Optional[str] = Query(default=None, max_length=128),
) -> List[Dict[str, str]]:
    root = _project_root(manager, project_id)
    with _http():
        scope = (await _store.get(project_id, source_id)).get("scope") or {}
        connector = await _connector(
            root, project_id, source_id, current_user, action="browse", schema=schema
        )
        try:
            tables = await asyncio.to_thread(connector.list_tables, schema)
        finally:
            connector.close()
    return [t for t in tables if in_scope(scope, schema, t["name"])]


@router.get(
    "/{project_id}/sources/{source_id}/tables/preview",
    dependencies=READ,
    summary="The first rows of a table",
)
async def preview_table(
    project_id: str,
    source_id: str,
    manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
    table: str = Query(..., max_length=256),
    schema: Optional[str] = Query(default=None, max_length=128),
    limit: int = Query(default=50, ge=1, le=500),
) -> Dict[str, Any]:
    from ducta_server.server.services.data_access import note_read

    root = _project_root(manager, project_id)
    with _http():
        connector = await _connector(root, project_id, source_id, current_user, action="preview",
                                     schema=schema, table=table)  # fmt: skip
        try:
            data: Dict[str, Any] = dict(
                labelled(await asyncio.to_thread(connector.preview, schema, table, limit))
            )
        finally:
            connector.close()
    note_read("source_rows", project=project_id, source=source_id, table=table)
    return data


@router.post(
    "/{project_id}/sources/{source_id}/import",
    response_model=SourceOut,
    status_code=202,
    summary="Import tables of a database source into the project",
    dependencies=WRITE,
)
async def import_tables(
    project_id: str,
    source_id: str,
    body: ImportTablesIn,
    background: BackgroundTasks,
    manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
) -> SourceOut:
    root = _project_root(manager, project_id)
    with _http():
        for t in body.tables:
            connector = await _connector(root, project_id, source_id, current_user, action="import",
                                         schema=t.schema_name, table=t.table)  # fmt: skip
            connector.close()
        source = await _store.claim(
            project_id, source_id, "importing", {"connected", "ready", "failed"}
        )
    tables = [{"schema": t.schema_name, "table": t.table} for t in body.tables]
    background.add_task(
        _run_table_import, root, project_id, source_id, tables, source["slug"],
        source.get("description"), current_user.username, current_user,
    )  # fmt: skip
    return _out(source)


async def _run_table_import(
    root: Path, project_id: str, source_id: str, tables: List[Dict[str, Any]], slug: str,
    description: Optional[str], owner: str, user: Any = None,
) -> None:  # fmt: skip
    source = await _store.get(project_id, source_id)
    try:
        connector = await _connector(root, project_id, source_id, user)
        try:
            result = await asyncio.to_thread(
                importer.import_tables, root, connector, tables, slug=slug,
                description=description, owner=owner,
            )  # fmt: skip
        finally:
            connector.close()
    except (*CONNECT_ERRORS, HTTPException) as e:
        message = getattr(e, "message", None) or getattr(e, "detail", str(e))
        await _store.update(project_id, source_id, status="failed",
                            details={**source["details"], "last_error": message})  # fmt: skip
        return
    except Exception as e:  # noqa: BLE001 — recorded on the source
        logger.exception("CONNECT import of source {} failed", source_id)
        await _store.update(
            project_id, source_id, status="failed",
            details={**source["details"], "last_error": f"The import failed unexpectedly: {type(e).__name__}"},
        )  # fmt: skip
        return
    # Tables imported earlier stay listed (with their declared keys) beside the new ones.
    imported = {t["dataset"]: t for t in (source["details"].get("tables") or [])}
    imported.update({t["dataset"]: t for t in result["tables"]})
    result["tables"] = list(imported.values())
    result["engine_chosen"] = await _choose_engine(root)
    await _store.update(project_id, source_id, status="ready",
                        details={**source["details"], **result, "last_error": None})  # fmt: skip


# ── connectors, describe, explore, engine ──────────────────────────────────


@router.get(
    "/{project_id}/sources/connectors",
    dependencies=READ,
    summary="The kinds of source this server can connect to",
)
async def list_connectors(project_id: str, manager: WorkspaceManagerDep) -> List[Dict[str, Any]]:
    _project_root(manager, project_id)
    return connectors.describe_types()


@router.get(
    "/{project_id}/sources/engine",
    dependencies=READ,
    summary="The engine the project runs on, and the one its data calls for",
)
async def get_engine(project_id: str, manager: WorkspaceManagerDep) -> Dict[str, Any]:
    root = _project_root(manager, project_id)
    with _http():
        return await asyncio.to_thread(engine_choice.recommend, root)


@router.put(
    "/{project_id}/sources/engine",
    dependencies=CONFIGURE,
    summary="Choose the engine the project runs on (pandas: no Java; spark)",
)
async def put_engine(
    project_id: str, body: EngineIn, manager: WorkspaceManagerDep
) -> Dict[str, Any]:
    root = _project_root(manager, project_id)
    with _http():
        return await asyncio.to_thread(engine_choice.set_engine, root, body.engine)


@router.get(
    "/{project_id}/sources/{source_id}/tables/describe",
    dependencies=READ,
    summary="A table's columns, and the keys and comment the database declares",
)
async def describe_table(
    project_id: str,
    source_id: str,
    manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
    table: str = Query(..., max_length=256),
    schema: Optional[str] = Query(default=None, max_length=128),
) -> Dict[str, Any]:
    root = _project_root(manager, project_id)
    with _http():
        connector = await _connector(root, project_id, source_id, current_user, action="describe",
                                     schema=schema, table=table)  # fmt: skip
        try:
            return dict(labelled(await asyncio.to_thread(connector.describe, schema, table)))
        finally:
            connector.close()


@router.post(
    "/{project_id}/sources/{source_id}/tables/explore",
    # Profiling a sample is UNDERSTAND's work (and writes the project's explore cache).
    dependencies=[*READ, Depends(require_permission("understand.run"))],
    summary="Profile a sample of a table before importing it (cached for a day)",
)
async def explore_table(
    project_id: str,
    source_id: str,
    body: ExploreIn,
    manager: WorkspaceManagerDep,
    current_user: CurrentUserDep,
) -> Dict[str, Any]:
    from ducta_server.server.services.data_access import note_read

    root = _project_root(manager, project_id)
    with _http():
        connector = await _connector(root, project_id, source_id, current_user, action="sample",
                                     schema=body.schema_name, table=body.table)  # fmt: skip
        try:
            data = await asyncio.to_thread(
                explore.explore_table, root, connector, source_id, body.schema_name, body.table,
                rows=body.rows, refresh=body.refresh,
            )  # fmt: skip
        finally:
            connector.close()
    note_read("source_sample", project=project_id, source=source_id, table=body.table)
    return data


# ── bindings: a connection made available to the project ────────────────────


class BindIn(BaseModel):
    connection_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=2000)
    scope: Dict[str, List[str]] = Field(default_factory=dict)


class ScopeIn(BaseModel):
    scope: Dict[str, List[str]] = Field(default_factory=dict)


def _clean_scope(scope: Dict[str, List[str]]) -> Dict[str, List[str]]:
    unknown = set(scope) - {"schemas", "tables"}
    if unknown:
        raise ConnectError("A scope lists 'schemas' and/or 'tables'.")
    return {
        k: sorted({str(v).strip() for v in vals if str(v).strip()})
        for k, vals in scope.items()
        if vals
    }


@router.post(
    "/{project_id}/sources/bind",
    response_model=SourceOut,
    status_code=201,
    summary="Make an existing connection available to this project, within a scope",
    dependencies=WRITE,
)
async def bind_connection(project_id: str, body: BindIn, manager: WorkspaceManagerDep,
                          current_user: CurrentUserDep) -> SourceOut:  # fmt: skip
    _project_root(manager, project_id)
    with _http():
        conn = await _connections.require(body.connection_id, current_user, "use")
        if conn["status"] != "registered":
            raise ConnectError(f"The connection is {conn['status']}.", status=409)
        source = await _store.create(
            project_id, name=body.name.strip(),
            slug=importer.slugify(body.name, await _store.slugs(project_id)),
            kind=conn["kind"], description=body.description, owner_id=current_user.id,
            owner_name=current_user.username, status="connected", config=conn["config"],
            connection_id=conn["id"], scope=_clean_scope(body.scope),
        )  # fmt: skip
    return _out(source)


@router.patch(
    "/{project_id}/sources/{source_id}/scope",
    response_model=SourceOut,
    summary="Change what of the connection this project may read",
    dependencies=WRITE,
)
async def set_scope(project_id: str, source_id: str, body: ScopeIn, manager: WorkspaceManagerDep,
                    current_user: CurrentUserDep) -> SourceOut:  # fmt: skip
    _project_root(manager, project_id)
    with _http():
        source = await _store.get(project_id, source_id)
        if source.get("connection_id"):
            await _connections.require(source["connection_id"], current_user, "use")
        return _out(await _store.update(project_id, source_id, scope=_clean_scope(body.scope)))


class LiveIn(BaseModel):
    tables: List[TableRef] = Field(min_length=1, max_length=50)


#: CONNECT kinds Ducta's engine reads live (its JDBC source types).
LIVE_KINDS = {"postgresql": "postgresql", "mysql": "mysql", "sqlserver": "sqlserver"}


STORAGE_KINDS = ("folder", "s3", "gcs", "adls")
_FORMAT_OF = {".csv": "csv", ".tsv": "csv", ".txt": "csv", ".parquet": "parquet", ".json": "json",
              ".jsonl": "json"}  # fmt: skip


def storage_uri(kind: str, config: Dict[str, Any], folder: Optional[str], name: str) -> str:
    """Where the engine reads a live file or pattern: a URI its readers (Spark, pandas) know."""
    parts = [
        p.strip("/") for p in (config.get("prefix") or "", folder or "", name) if p and p.strip("/")
    ]
    tail = "/".join(parts)
    if kind == "folder":
        return "/".join(p for p in (str(config.get("location") or ".").rstrip("/"), tail) if p)
    if kind == "s3":
        return f"s3a://{config['location']}/{tail}"
    if kind == "gcs":
        return f"gs://{config['location']}/{tail}"
    return f"abfss://{config['location']}@{config['account_name']}.dfs.core.windows.net/{tail}"


async def _make_storage_live(root: Path, project_id: str, source: Dict[str, Any], conn: Dict[str, Any],
                             body: Any, user: Any) -> SourceOut:  # fmt: skip
    """Live files: catalog datasets naming their remote path; the engine reads them at run
    time with credentials the server gives each run."""
    entries: Dict[str, Dict[str, Any]] = {}
    for t in body.tables:
        if not in_scope(source.get("scope") or {}, t.schema_name, t.table):
            raise ConnectError(f"'{t.table}' is outside what this project may read.", status=403)
        fmt = _FORMAT_OF.get(Path(t.table).suffix.lower())
        if fmt is None:
            raise ConnectError(
                f"'{t.table}' is landed, not read live (Excel needs importing).", status=409
            )
        leaf = importer.slugify(Path(t.table).stem.replace("*", "all"))
        entry: Dict[str, Any] = {"format": fmt, "path": storage_uri(conn["kind"], conn["config"], t.schema_name, t.table),
                                 "metadata": {"imported_from": {"kind": conn["kind"], "mode": "live",
                                                                "connection": conn["id"], "ref": t.table}}}  # fmt: skip
        if fmt == "csv":
            entry["options"] = {"header": "true"}
        entries[f"sources.{source['slug']}.{leaf}"] = entry

    def declare() -> List[str]:
        store = importer.store_for(root)
        known = store.project().catalog or {}
        return list(store.add_datasets({k: v for k, v in entries.items() if k not in known},
                                       message="connect: live files") or [])  # fmt: skip

    await asyncio.to_thread(declare)
    live = sorted({*(source["details"].get("live") or []), *entries})
    updated = await _store.update(project_id, source["id"], details={**source["details"], "live": live,
                                                                      "datasets": sorted({*(source["details"].get("datasets") or []), *entries})})  # fmt: skip
    await _connections.log(project_id=project_id, source_id=source["id"], connection_id=conn["id"],
                           user=user, action="live", ref=",".join(entries))  # fmt: skip
    return _out(updated)


async def _make_catalog_live(root: Path, project_id: str, source: Dict[str, Any], conn: Dict[str, Any],
                             body: Any, user: Any) -> SourceOut:  # fmt: skip
    """Live Unity Catalog tables: catalog datasets naming ``catalog.schema.table``, which the
    engine reads natively on Databricks."""
    catalog = conn["config"].get("catalog")
    entries: Dict[str, Dict[str, Any]] = {}
    for t in body.tables:
        if not t.schema_name:
            raise ConnectError("Name the schema of a Unity Catalog table.")
        if not in_scope(source.get("scope") or {}, t.schema_name, t.table):
            raise ConnectError(f"'{t.table}' is outside what this project may read.", status=403)
        entries[f"sources.{source['slug']}.{importer.slugify(t.table)}"] = {
            "format": "delta", "table": f"{catalog}.{t.schema_name}.{t.table}",
            "metadata": {"imported_from": {"kind": "databricks", "mode": "live", "connection": conn["id"]}},
        }  # fmt: skip

    def declare() -> None:
        store = importer.store_for(root)
        known = store.project().catalog or {}
        store.add_datasets(
            {k: v for k, v in entries.items() if k not in known}, message="connect: live UC tables"
        )

    await asyncio.to_thread(declare)
    live = sorted({*(source["details"].get("live") or []), *entries})
    updated = await _store.update(project_id, source["id"], details={**source["details"], "live": live,
                                                                      "datasets": sorted({*(source["details"].get("datasets") or []), *entries})})  # fmt: skip
    await _connections.log(project_id=project_id, source_id=source["id"], connection_id=conn["id"],
                           user=user, action="live", ref=",".join(entries))  # fmt: skip
    return _out(updated)


@router.post(
    "/{project_id}/sources/{source_id}/live",
    response_model=SourceOut,
    summary="Read tables live at run time (no copy): the engine reads them, with credentials "
    "the server injects into each run",
    dependencies=WRITE,
)
async def make_live(project_id: str, source_id: str, body: LiveIn, manager: WorkspaceManagerDep,
                    current_user: CurrentUserDep) -> SourceOut:  # fmt: skip
    root = _project_root(manager, project_id)
    with _http():
        source = await _store.get(project_id, source_id)
        if not source.get("connection_id"):
            raise ConnectError("Only a source bound to a connection can be read live.", status=409)
        conn = await _connections.get(source["connection_id"])
        if conn["kind"] == "databricks":
            return await _make_catalog_live(root, project_id, source, conn, body, current_user)
        if conn["kind"] in STORAGE_KINDS:
            return await _make_storage_live(root, project_id, source, conn, body, current_user)
        kind = LIVE_KINDS.get(conn["kind"])
        if kind is None:
            raise ConnectError(f"A {conn['kind']} source is imported, not read live.", status=409)
        for t in body.tables:
            if not in_scope(source.get("scope") or {}, t.schema_name, t.table):
                raise ConnectError(
                    f"'{t.table}' is outside what this project may read.", status=403
                )
        cfg = conn["config"]

        def declare() -> None:
            # The engine's sources file names how to reach it; never a credential.
            from ducta_server.engine.edit import IngestionService

            IngestionService(root).declare_source(
                source["slug"], kind, str(cfg.get("host")), int(cfg.get("port") or 0) or
                IngestionService.default_port(kind), str(cfg.get("database")),
                description=f"Live source '{source['name']}' (DUCTA connection {conn['name']})",
            )  # fmt: skip

        await asyncio.to_thread(declare)
        live = sorted({*(source["details"].get("live") or []),
                       *(".".join(p for p in (t.schema_name, t.table) if p) for t in body.tables)})  # fmt: skip
        snippets = {
            t: {"kind": "ingest", "ingest": {"source": source["slug"], "table": t}} for t in live
        }
        updated = await _store.update(project_id, source_id,
                                      details={**source["details"], "live": live, "ingest_nodes": snippets})  # fmt: skip
        await _connections.log(project_id=project_id, source_id=source_id, connection_id=conn["id"],
                               user=current_user, action="live", ref=",".join(live))  # fmt: skip
    return _out(updated)


@router.get(
    "/{project_id}/sources/access-log",
    summary="Who read what through the project's sources",
    dependencies=READ,
)
async def access_log(project_id: str, manager: WorkspaceManagerDep) -> List[Dict[str, Any]]:
    _project_root(manager, project_id)
    with _http():
        return await _connections.access_log(project_id)


# ── one source ──────────────────────────────────────────────────────────────


@router.get(
    "/{project_id}/sources/{source_id}",
    response_model=SourceOut,
    summary="One source, with its status",
    dependencies=READ,
)
async def get_source(
    project_id: str, source_id: str, manager: WorkspaceManagerDep, datasets_svc: DatasetServiceDep
) -> SourceOut:
    _project_root(manager, project_id)
    with _http():
        source = await _store.get(project_id, source_id)
    return _out(source, await _usage(datasets_svc, project_id))


@router.delete(
    "/{project_id}/sources/{source_id}",
    status_code=204,
    summary=(
        "Remove a source. With data=delete its imported datasets leave the catalog and the "
        "disk too, unless a node reads them (409); with data=keep they stay, frozen"
    ),
    dependencies=WRITE,
)
async def delete_source(
    project_id: str,
    source_id: str,
    manager: WorkspaceManagerDep,
    datasets_svc: DatasetServiceDep,
    data: Literal["keep", "delete"] = Query(default="keep"),
) -> None:
    root = _project_root(manager, project_id)
    with _http():
        source = await _store.get(project_id, source_id)
        if source["status"] == "importing":
            raise ConnectError("The source is importing: wait for it to finish.", status=409)
    datasets = _source_datasets(source)
    if data == "delete" and datasets:
        usage = await _usage(datasets_svc, project_id)
        readers = sorted(
            {f"{r['pipeline'] or '?'} › {r['node']}" for d in datasets for r in usage.get(d, [])}
        )
        if readers:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Nodes still read this source's data: {', '.join(readers)}. "
                    "Change those nodes first, or keep the data."
                ),
            )
        await asyncio.to_thread(_drop_imported, root, datasets)
    with _http():
        await _store.delete(project_id, source_id)
    # Revoked: live reads stop — the engine's sources file no longer names it, so a node
    # that ingests from it fails validation, naming the source.
    if (source.get("details") or {}).get("live"):
        live_root = _project_root(manager, project_id)

        def forget() -> None:
            from ducta_server.engine.edit import IngestionService, IngestionServiceError

            try:
                IngestionService(live_root).delete_connection(source["slug"])
            except IngestionServiceError:
                pass

        await asyncio.to_thread(forget)
    # Revoked: imported copies kept stay, frozen — they can no longer be refreshed.
    if data == "keep" and datasets:

        def freeze() -> None:
            store = importer.store_for(root)
            known = store.project().catalog or {}
            store.update_datasets(
                {
                    d: {"metadata": {"imported_from": {"frozen": True}}}
                    for d in datasets
                    if d in known
                },
                message="connect: source revoked; imported data frozen",
            )

        try:
            await asyncio.to_thread(freeze)
        except Exception as e:  # noqa: BLE001 — the source is gone either way; said in the log
            logger.warning("Could not mark the datasets of source {} frozen: {}", source_id, e)
