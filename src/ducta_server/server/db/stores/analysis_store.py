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

Horizon 2's records: data products, dashboards, and each tile's snapshots —
the answer as computed on one certified run, kept so a failed or uncertified run never
replaces what was certified.
"""

from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy import select

from ducta_server.server.db.models import DashboardRow, DataProductRow, TileSnapshotRow
from ducta_server.server.db.stores.understand_store import _factory, _utc
from ducta_server.understand.errors import NotFound


def _product(row: DataProductRow) -> Dict[str, Any]:
    return {"id": row.id, "project_id": row.project_id, "dataset": row.dataset, "name": row.name,
            "status": row.status, **json.loads(row.data or "{}"),
            "created_at": _utc(row.created_at), "updated_at": _utc(row.updated_at)}  # fmt: skip


def _dashboard(row: DashboardRow) -> Dict[str, Any]:
    return {"id": row.id, "project_id": row.project_id, "name": row.name,
            "tiles": json.loads(row.data or "{}").get("tiles", []),
            "created_at": _utc(row.created_at), "updated_at": _utc(row.updated_at)}  # fmt: skip


class AnalysisStore:
    # ── data products ──────────────────────────────────────────────────
    async def publish(
        self, project_id: str, dataset: str, name: str, data: Dict[str, Any]
    ) -> Dict[str, Any]:
        row = DataProductRow(id=uuid.uuid4().hex, project_id=project_id, dataset=dataset, name=name,
                             data=json.dumps(data, default=str))  # fmt: skip
        async with _factory()() as session:
            session.add(row)
            await session.commit()
            return _product(row)

    async def products(
        self, project_id: str, include_unpublished: bool = False
    ) -> List[Dict[str, Any]]:
        async with _factory()() as session:
            q = select(DataProductRow).where(DataProductRow.project_id == project_id)
            if not include_unpublished:
                q = q.where(DataProductRow.status == "published")
            return [
                _product(r)
                for r in (await session.execute(q.order_by(DataProductRow.name))).scalars()
            ]

    async def product(self, project_id: str, product_id: str) -> Dict[str, Any]:
        async with _factory()() as session:
            row = await session.get(DataProductRow, product_id)
            if row is None or row.project_id != project_id:
                raise NotFound("No such data product.")
            return _product(row)

    async def set_product_status(
        self, project_id: str, product_id: str, status: str
    ) -> Dict[str, Any]:
        async with _factory()() as session:
            row = await session.get(DataProductRow, product_id)
            if row is None or row.project_id != project_id:
                raise NotFound("No such data product.")
            row.status = status
            await session.commit()
            return _product(row)

    # ── dashboards ─────────────────────────────────────────────────────
    async def create_dashboard(self, project_id: str, name: str) -> Dict[str, Any]:
        row = DashboardRow(
            id=uuid.uuid4().hex, project_id=project_id, name=name, data=json.dumps({"tiles": []})
        )
        async with _factory()() as session:
            session.add(row)
            await session.commit()
            return _dashboard(row)

    async def dashboards(self, project_id: str) -> List[Dict[str, Any]]:
        async with _factory()() as session:
            rows = (await session.execute(select(DashboardRow).where(DashboardRow.project_id == project_id)
                                          .order_by(DashboardRow.name))).scalars()  # fmt: skip
            return [_dashboard(r) for r in rows]

    async def dashboard(self, project_id: str, dashboard_id: str) -> Dict[str, Any]:
        async with _factory()() as session:
            row = await session.get(DashboardRow, dashboard_id)
            if row is None or row.project_id != project_id:
                raise NotFound("No such dashboard.")
            return _dashboard(row)

    async def set_tiles(
        self, project_id: str, dashboard_id: str, tiles: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        async with _factory()() as session:
            row = await session.get(DashboardRow, dashboard_id)
            if row is None or row.project_id != project_id:
                raise NotFound("No such dashboard.")
            row.data = json.dumps({"tiles": tiles}, default=str)
            await session.commit()
            return _dashboard(row)

    async def delete_dashboard(self, project_id: str, dashboard_id: str) -> None:
        async with _factory()() as session:
            row = await session.get(DashboardRow, dashboard_id)
            if row is None or row.project_id != project_id:
                raise NotFound("No such dashboard.")
            await session.delete(row)
            await session.commit()

    # ── snapshots ──────────────────────────────────────────────────────
    async def add_snapshot(
        self, dashboard_id: str, tile_id: str, run_id: str, answer: Dict[str, Any], env: str
    ) -> None:
        async with _factory()() as session:
            session.add(TileSnapshotRow(id=uuid.uuid4().hex, dashboard_id=dashboard_id, tile_id=tile_id,
                                        run_id=run_id, env=env, answer=json.dumps(answer, default=str)))  # fmt: skip
            await session.commit()

    async def latest_snapshot(
        self, dashboard_id: str, tile_id: str, env: str
    ) -> Optional[Dict[str, Any]]:
        """The tile's newest snapshot computed in *env*: another environment's is not it."""
        async with _factory()() as session:
            row = (await session.execute(
                select(TileSnapshotRow).where(TileSnapshotRow.dashboard_id == dashboard_id,
                                              TileSnapshotRow.tile_id == tile_id,
                                              TileSnapshotRow.env == env)
                .order_by(TileSnapshotRow.created_at.desc()).limit(1)
            )).scalar_one_or_none()  # fmt: skip
            if row is None:
                return None
            return {
                "run_id": row.run_id,
                "answer": json.loads(row.answer),
                "taken_at": _utc(row.created_at),
            }
