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

Databases as sources: test, register, browse schemas and tables, preview, describe,
explore and import; the connectors and the engine a project's imports use.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from loguru import logger

from ducta_server.connect import connectors, engine_choice, explore, importer
from ducta_server.connect.columns import labelled
from ducta_server.connect.database import DatabaseConnector, DatabaseSpec, check_database
from ducta_server.connect.errors import CONNECT_ERRORS
from ducta_server.connect.secrets import encrypt
from ducta_server.server.dependencies import CurrentUserDep, WorkspaceManagerDep, require_permission
from ducta_server.server.routes.sources.common import (
    CONFIGURE,
    READ,
    WRITE,
    CreateDatabaseIn,
    DatabaseIn,
    EngineIn,
    ExploreIn,
    ImportTablesIn,
    SourceOut,
    _allow_keychain,
    _connections,
    _connector,
    _out,
    _project_root,
    _store,
    in_scope,
)
from ducta_server.server.routes.sources.files import _choose_engine

router = APIRouter(prefix="/projects", tags=["Sources"])


@router.post(
    "/{project_id}/sources/databases/test",
    summary="Test a database connection without saving it",
    dependencies=WRITE,
)
async def test_database(
    project_id: str, body: DatabaseIn, manager: WorkspaceManagerDep
) -> Dict[str, Any]:
    root = _project_root(manager, project_id)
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
