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

One source: read it, or remove it (and, if asked, the data it brought in).
"""

from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from loguru import logger

from ducta_server.connect import importer
from ducta_server.connect.errors import ConnectError
from ducta_server.server.dependencies import WorkspaceManagerDep
from ducta_server.server.routes._project_deps import DatasetServiceDep
from ducta_server.server.routes.sources.common import (
    READ,
    WRITE,
    SourceOut,
    _drop_imported,
    _out,
    _project_root,
    _source_datasets,
    _store,
    _usage,
)

router = APIRouter(prefix="/projects", tags=["Sources"])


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
