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

Which chart, if any, shows an answer: decided by the shape of the result, not by a
model. One number gets no chart; the table is always there.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

#: More categories than this read better as a table.
MAX_BARS = 30
#: A pie only for a few parts of a whole.
PIE_PARTS = (2, 6)


def _numbers(rows: Sequence[Sequence[Any]], index: int) -> List[float]:
    return [float(r[index]) for r in rows if isinstance(r[index], (int, float))]


def choose(
    intent: str, columns: Sequence[Dict[str, Any]], rows: Sequence[Sequence[Any]]
) -> Optional[Dict[str, Any]]:
    """``{"type": "bar"|"line"|"pie", "x", "series", "group"?, "horizontal"?}`` or ``None``."""
    if not rows:
        return None
    names = [c["name"] for c in columns]
    time = next((c["name"] for c in columns if c["role"] == "time"), None)
    dims = [c["name"] for c in columns if c["role"] == "dimension"]
    metrics = [c["name"] for c in columns if c["role"] == "metric"]
    previous = [c["name"] for c in columns if c["role"] == "previous"]
    if not metrics or (not time and not dims):
        return None  # one number: a chart adds nothing
    if time:
        if len(rows) < 2:
            return None
        chart: Dict[str, Any] = {"type": "line", "x": time, "series": metrics}
        if dims:
            chart["group"] = dims[0]
        return chart
    x = dims[0]
    if intent == "share" and len(metrics) == 1 and PIE_PARTS[0] <= len(rows) <= PIE_PARTS[1]:
        values = _numbers(rows, names.index(metrics[0]))
        if len(values) == len(rows) and all(v >= 0 for v in values) and sum(values) > 0:
            return {"type": "pie", "x": x, "series": metrics}
    if len(rows) > MAX_BARS:
        return None
    series = (
        [s for pair in zip(metrics, previous, strict=False) for s in pair] if previous else metrics
    )
    return {"type": "bar", "x": x, "series": series, "horizontal": intent == "ranking"}
