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

Landing a database table as Parquet, in batches, without Spark: the whole table, or a
bounded sample of it. The connector is :class:`ducta_server.connect.database.BrowsingConnector` (or any
object with its ``read_batches`` and ``preview``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional


def table_to_parquet(
    connector: Any,
    schema: Optional[str],
    table: str,
    target: Path,
    *,
    max_rows: Optional[int] = None,
    max_bytes: Optional[int] = None,
    batch_size: int = 50_000,
) -> Dict[str, Any]:
    """A table read in batches into one Parquet file at *target*: the whole table, or its
    first *max_rows* rows and about *max_bytes* in memory, whichever comes first.

    The one writer behind landing a table and taking a sample of it.
    Returns ``{"rows", "stopped_by"}`` (``"rows"``, ``"bytes"`` or ``None``). An empty
    table still gets a file, with its columns.
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    if max_rows is not None:
        batch_size = max(1, min(batch_size, max_rows))
    writer = None
    rows = 0
    size = 0
    stopped_by: Optional[str] = None
    try:
        for frame in connector.read_batches(schema, table, batch_size=batch_size, limit=max_rows):
            if max_rows is not None:
                frame = frame.iloc[: max_rows - rows]
            batch = pa.Table.from_pandas(frame, preserve_index=False)
            if writer is None:
                writer = pq.ParquetWriter(str(target), batch.schema)
            writer.write_table(batch.cast(writer.schema))
            rows += batch.num_rows
            if max_bytes is not None:
                size += int(frame.memory_usage(deep=True).sum())
                if size >= max_bytes:
                    stopped_by = "bytes"
                    break
            if max_rows is not None and rows >= max_rows:
                stopped_by = "rows"
                break
    finally:
        if writer is not None:
            writer.close()
    if writer is None:  # an empty table: still a file, with its columns
        columns = connector.preview(schema, table, limit=1)["columns"]
        pq.write_table(
            pa.table({c["name"]: pa.array([], type=pa.string()) for c in columns}), str(target)
        )
    return {"rows": rows, "stopped_by": stopped_by}
