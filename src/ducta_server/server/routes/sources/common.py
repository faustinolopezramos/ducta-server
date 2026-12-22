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

What the sources routes share: permissions, request and response models, and helpers.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, cast

from fastapi import Depends, HTTPException
from loguru import logger
from pydantic import BaseModel, Field

from ducta_server.connect import connectors, explore, importer
from ducta_server.connect.columns import labelled
from ducta_server.connect.database import DatabaseConnector
from ducta_server.connect.errors import ConnectError
from ducta_server.connect.secrets import decrypt
from ducta_server.server.config import get_settings
from ducta_server.server.db.stores.connection_store import ConnectionStore
from ducta_server.server.db.stores.source_store import SourceStore
from ducta_server.server.dependencies import require_permission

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


def _project_root(manager: Any, project_id: str) -> Path:
    root = manager.require_project(project_id).root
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
    try:
        store.remove_datasets(datasets, message="connect: source removed with its data")
    except Exception as e:  # noqa: BLE001 — refused by validation: say why, change nothing
        raise ConnectError(f"The data could not be removed: {e}", status=409) from e
    for folder in folders:
        shutil.rmtree(folder, ignore_errors=True)
