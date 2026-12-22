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

Sources bound to a shared connection: binding, scope, reading live, and who read what.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ducta_server.connect import importer
from ducta_server.connect.errors import ConnectError
from ducta_server.server.dependencies import CurrentUserDep, WorkspaceManagerDep
from ducta_server.server.routes.sources.common import (
    READ,
    WRITE,
    SourceOut,
    TableRef,
    _connections,
    _out,
    _project_root,
    _store,
    in_scope,
)

router = APIRouter(prefix="/projects", tags=["Sources"])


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
            raise ConnectError(f"'{t.table}' is outside what this project may read.", status=403)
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
    return await _connections.access_log(project_id)
