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

Explore a table before importing it (ADR 0003 §6): a bounded sample, written as Parquet
to the project's explore cache, profiled by UNDERSTAND through Ducta's query service.

* The sample is the table's first rows, at most :data:`SAMPLE_ROWS` and about
  :data:`SAMPLE_MAX_BYTES` (whichever comes first). Its statistics are labelled as a
  sample's: nothing here claims to know the whole table.
* The cache is the project's (``.ducta/cache/explore/<key>/``), never shared with another
  project, and expires after :data:`CACHE_TTL_SECONDS`. It is not a catalog dataset:
  no pipeline can read it.
* Nothing here needs Spark.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from ducta_server.connect.errors import CONNECT_ERRORS, ConnectError

CACHE_DIR = ".ducta/cache/explore"
SAMPLE_ROWS = 10_000
SAMPLE_MAX_BYTES = 50 * 1024 * 1024
CACHE_TTL_SECONDS = 24 * 3600
_BATCH = 5_000


def cache_key(source_id: str, schema: Optional[str], table: str) -> str:
    raw = json.dumps([source_id, schema or "", table])
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def cache_root(project_root: Path) -> Path:
    return Path(project_root) / CACHE_DIR


def purge_expired(project_root: Path, now: Optional[float] = None) -> int:
    """Remove samples older than the TTL; returns how many went."""
    base = cache_root(project_root)
    if not base.is_dir():
        return 0
    cutoff = (now or time.time()) - CACHE_TTL_SECONDS
    removed = 0
    for directory in base.iterdir():
        if directory.is_dir() and directory.stat().st_mtime < cutoff:
            shutil.rmtree(directory, ignore_errors=True)
            removed += 1
    return removed


def write_sample(
    connector: Any,
    schema: Optional[str],
    table: str,
    target: Path,
    *,
    rows: int = SAMPLE_ROWS,
    max_bytes: int = SAMPLE_MAX_BYTES,
) -> Dict[str, Any]:
    """The table's first *rows* rows (fewer past *max_bytes* in memory) as Parquet at
    *target*, through the importer's writer. Returns ``{"rows", "stopped_by"}``."""
    from ducta_server.connect.land.tables import table_to_parquet

    return table_to_parquet(
        connector, schema, table, target, max_rows=rows, max_bytes=max_bytes, batch_size=_BATCH
    )


def explore_table(
    project_root: Path,
    connector: Any,
    source_id: str,
    schema: Optional[str],
    table: str,
    *,
    rows: int = SAMPLE_ROWS,
    max_bytes: int = SAMPLE_MAX_BYTES,
    refresh: bool = False,
) -> Dict[str, Any]:
    """A profile of the table's sample, cached for a day.

    The result is what UNDERSTAND's profile says, plus ``sample`` (rows read, why the read
    stopped, when) and ``on_sample: True``. The database's declared keys come with it,
    so a person sees what identifies a row before importing anything.
    """
    from ducta_server.understand.errors import UnderstandError
    from ducta_server.understand.profiles import measure
    from ducta_server.understand.reader import DatasetFiles

    if rows < 1 or max_bytes < 1:
        raise ConnectError("A sample needs at least one row and one byte.")
    purge_expired(project_root)
    directory = cache_root(project_root) / cache_key(source_id, schema, table)
    result_file = directory / "explore.json"
    if not refresh and result_file.is_file():
        cached: Dict[str, Any] = json.loads(result_file.read_text(encoding="utf-8"))
        if cached.get("sample", {}).get("requested_rows") == rows:
            return {**cached, "cached": True}

    shutil.rmtree(directory, ignore_errors=True)
    directory.mkdir(parents=True)
    data = directory / "part-0.parquet"
    taken = write_sample(connector, schema, table, data, rows=rows, max_bytes=max_bytes)
    name = f"explore.{table}"
    try:
        profile = measure(
            project_root,
            "explore",
            name,
            sample_rows=max(rows, 1),
            files=DatasetFiles(name=name, format="parquet", path=directory, files=[data]),
        )
    except UnderstandError as e:
        shutil.rmtree(directory, ignore_errors=True)
        raise ConnectError(f"The sample could not be profiled: {e.message}") from e
    keys: Dict[str, Any] = {"primary_key": [], "foreign_keys": []}
    if hasattr(connector, "describe"):
        try:
            described = connector.describe(schema, table)
            keys = {k: described.get(k) or [] for k in ("primary_key", "foreign_keys")}
            keys["comment"] = described.get("comment")
        except CONNECT_ERRORS:
            pass
    out = {
        "schema": schema,
        "table": table,
        "on_sample": True,
        "sample": {
            "rows": taken["rows"],
            "requested_rows": rows,
            "max_bytes": max_bytes,
            "stopped_by": taken["stopped_by"],
            "taken_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        },
        "declared": keys,
        "profile": profile,
    }
    result_file.write_text(json.dumps(out, default=str), encoding="utf-8")
    return {**out, "cached": False}
