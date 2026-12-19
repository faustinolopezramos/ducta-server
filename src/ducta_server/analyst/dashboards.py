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

Dashboards (Horizon 2): tiles are plans over data products, and what a
tile shows is a *snapshot* — its answer computed on one certified run. A refresh takes a
new snapshot only when the product has a newer certified run, so a failed or
uncertified run never replaces what was certified. Reports render a dashboard as
Markdown with its provenance.

The store and how a question's scope is built are given by the caller (the server).
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List

from ducta_server.analyst import answering, products

#: Builds the scope a question runs with (who asks, the approved vocabulary…).
ScopeFor = Callable[[], Awaitable[answering.Scope]]


async def refresh(store: Any, project_id: str, root: Path, env: str, dashboard_id: str,
                  scope_for: ScopeFor) -> Dict[str, List[str]]:  # fmt: skip
    """Each tile answered on its product's newest certified run, when newer than its
    last snapshot: ``{"refreshed": [tile ids], "kept": [tile ids]}``."""
    board = await store.dashboard(project_id, dashboard_id)
    refreshed, kept = [], []
    for tile in board["tiles"]:
        product = await store.product(project_id, tile["product_id"])
        fresh = await asyncio.to_thread(products.freshness, root, env, product["dataset"])
        certified = (fresh.get("certified") or {}).get("run_id")
        last = await store.latest_snapshot(dashboard_id, tile["id"], env)
        if not certified or (last and last["run_id"] == certified):
            kept.append(tile["id"])
            continue
        scope = await scope_for()
        # A snapshot is shown to everyone who reads the dashboard, not only to whoever
        # refreshed it: it never holds personal data.
        scope.can_read_pii = False
        answer = await asyncio.to_thread(products.answer_plan, product, tile["plan"], scope, fresh)
        await store.add_snapshot(dashboard_id, tile["id"], certified, answer, env)
        refreshed.append(tile["id"])
    return {"refreshed": refreshed, "kept": kept}


async def refresh_all(store: Any, project_id: str, root: Path, env: str,
                      scope_for: ScopeFor) -> Dict[str, Any]:  # fmt: skip
    """Every dashboard of the project refreshed; one dashboard's error does not stop the others."""
    out: Dict[str, Any] = {}
    for board in await store.dashboards(project_id):
        try:
            out[board["id"]] = await refresh(store, project_id, root, env, board["id"], scope_for)
        except Exception as e:  # noqa: BLE001
            out[board["id"]] = {
                "error": str(getattr(e, "message", None) or getattr(e, "detail", None) or e)
            }
    return out


async def view(
    store: Any, project_id: str, root: Path, env: str, dashboard_id: str
) -> Dict[str, Any]:
    """The dashboard with each tile's last certified snapshot and its warnings."""
    board = await store.dashboard(project_id, dashboard_id)
    tiles = []
    for tile in board["tiles"]:
        product = await store.product(project_id, tile["product_id"])
        fresh = await asyncio.to_thread(products.freshness, root, env, product["dataset"])
        snap = await store.latest_snapshot(dashboard_id, tile["id"], env)
        notes = products.warnings(product, fresh) + ([] if snap else ["Not computed yet: refresh."])
        tiles.append({**tile, "data_product": product["name"], "snapshot": snap, "warnings": notes})
    return {**board, "tiles": tiles}


def report(board: Dict[str, Any]) -> str:
    """A dashboard (as :func:`view` gives it) in Markdown, each tile with its provenance."""
    lines = [f"# {board['name']}", ""]
    for tile in board["tiles"]:
        lines += [f"## {tile['title']}", f"_Data product: {tile['data_product']}_", ""]
        snap = tile.get("snapshot")
        if not snap:
            lines += ["Not computed yet.", ""]
            continue
        result = snap["answer"].get("result") or {}
        names = [c["name"] for c in result.get("columns") or []]
        lines += ["| " + " | ".join(names) + " |", "|" + "---|" * len(names)]
        lines += ["| " + " | ".join("" if v is None else str(v) for v in row) + " |"
                  for row in result.get("rows") or []]  # fmt: skip
        run = (snap["answer"].get("provenance") or {}).get("certified_run") or {}
        by = (run.get("certified_by") or {}).get("username", "unknown")
        lines += [
            "",
            f"Certified run {run.get('run_id')} ({run.get('ended_at')}), certified by {by}.",
            "",
        ]
        lines += [f"> {w}" for w in tile.get("warnings") or []] + [""]
    return "\n".join(lines)
