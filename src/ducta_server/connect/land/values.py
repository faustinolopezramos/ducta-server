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

Column types and cell values as a reader meets them: the *kind* of a type however an
engine names it (DuckDB, Arrow, pandas, SQLAlchemy), column names a Parquet file can
take, and cells as JSON can carry them.

KINDS: ``text``, ``integer``, ``decimal``, ``date``, ``datetime``, ``time``, ``boolean``,
``binary``.
"""

from __future__ import annotations

import datetime as _dt
import decimal
import math
import re
from typing import Any, Dict, Iterable, List, Tuple


def kind_of(type_name: str) -> str:
    """The kind of a type as DuckDB, Arrow, pandas or SQLAlchemy names it."""
    t = str(type_name).strip().lower()
    if re.search(r"\b(bool|boolean|bit)\b", t):
        return "boolean"
    if "timestamp" in t or "datetime" in t or t.startswith("<m8"):
        return "datetime"
    if t == "date" or t.startswith("date32") or t.startswith("date64"):
        return "date"
    if t.startswith("time") and "zone" not in t:
        return "time"
    if re.search(r"(^u?int|integer|bigint|smallint|tinyint|hugeint|serial)", t):
        return "integer"
    if re.search(r"(decimal|numeric|double|float|real|money)", t):
        return "decimal"
    if re.search(r"(blob|binary|bytea|varbinary|image)", t):
        return "binary"
    return "text"


def describe(columns: Iterable[Tuple[str, Any]]) -> List[Dict[str, str]]:
    """``[{"name", "type", "kind"}]`` for ``(name, type)`` pairs."""
    return [{"name": str(n), "type": str(t), "kind": kind_of(str(t))} for n, t in columns]


def unique_names(names: Iterable[Any]) -> List[str]:
    """Column names a Parquet file can take: never empty, never repeated (case-insensitive)."""
    out: List[str] = []
    used: set = set()
    for i, raw in enumerate(names, start=1):
        name = "" if raw is None else str(raw).strip()
        if not name or name.lower() == "nan":
            name = f"column_{i}"
        candidate, k = name, 2
        while candidate.lower() in used:
            candidate, k = f"{name}_{k}", k + 1
        used.add(candidate.lower())
        out.append(candidate)
    return out


def jsonable(value: Any) -> Any:
    """A cell as JSON can carry it (dates as ISO text, decimals as numbers, no NaN)."""
    if value is None:
        return None
    if isinstance(value, float):
        return None if math.isnan(value) or math.isinf(value) else value
    if isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, (_dt.datetime, _dt.date, _dt.time)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<binary, {len(bytes(value))} bytes>"
    try:
        import pandas as pd

        if pd.isna(value):
            return None
        if isinstance(value, pd.Timestamp):
            return value.isoformat()
    except (TypeError, ValueError, ImportError):
        pass
    if hasattr(value, "item"):
        return jsonable(value.item())
    return str(value)


def rows_of(records: Iterable[Iterable[Any]], names: List[str]) -> List[Dict[str, Any]]:
    return [{n: jsonable(v) for n, v in zip(names, row, strict=False)} for row in records]


column_kind = kind_of
