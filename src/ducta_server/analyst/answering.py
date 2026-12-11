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

Answering a plan through Ducta's query service: plan → names resolved → SQL compiled → SQL validated →
run on a locked DuckDB → an answer that says how it was computed.

No model takes part here; :mod:`.agents` adds the model that turns a question into a
plan. ``trace`` is filled step by step, so the audit records how far a question got
even when it is refused.
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from datetime import time as dtime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Sequence

from ducta_server.analyst import chart
from ducta_server.analyst.compile import compile_plan
from ducta_server.analyst.errors import Refused, Unsupported
from ducta_server.analyst.plan import AnalyticPlan
from ducta_server.analyst.resolve import Resolved, resolve
from ducta_server.analyst.validate import validate
from ducta_server.analyst.vocabulary import Vocabulary, describe_filter
from ducta_server.understand import reader

#: The most bytes of rows an answer carries; rows past it are left out and said so.
MAX_RESULT_BYTES = 2_000_000


@dataclass
class Scope:
    """Where and as whom a question runs."""

    project_root: Path
    env: str
    vocabulary: Vocabulary
    today: date
    can_read_pii: bool = False
    #: Horizon 2 (ADR 0008): when set, the only datasets a question may read — the data
    #: products it is asked about. Checked after names resolve, before anything is read.
    allowed_datasets: Optional[FrozenSet[str]] = None


def json_value(value: Any) -> Any:
    """*value* as JSON can carry it (dates as ISO text, decimals as numbers, NaN as null)."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Decimal):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, (datetime, date, dtime)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return value.total_seconds()
    return str(value)


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def _rows(raw: Sequence[Sequence[Any]]) -> tuple[List[List[Any]], bool]:
    rows: List[List[Any]] = []
    size = 0
    for r in raw:
        row = [json_value(v) for v in r]
        size += len(json.dumps(row, default=str))
        if size > MAX_RESULT_BYTES:
            return rows, True
        rows.append(row)
    return rows, False


def _explain(r: Resolved) -> List[str]:
    plan = r.plan
    lines: List[str] = []
    shown = set()
    for m in r.metrics:
        unit = f" ({m.body['unit']})" if m.body.get("unit") else ""
        lines.append(f"{m.name}{unit} = {m.formula}, approved revision {m.revision}.")
        shown.add(m.name)
    for name in sorted((set(r.simple) | set(r.derived)) - shown):
        inner = r.simple.get(name) or r.derived[name]
        lines.append(f"{name} = {inner.formula}, approved revision {inner.revision}.")
    if r.window and r.time:
        lines.append(
            f"Period: {r.window.label} ({r.window.start.isoformat()} to "
            f"{r.window.last_day.isoformat()}), by the date in {r.time.column}; "
            "rows without a readable date are not counted."
        )
    elif plan.period is None or r.window is None:
        lines.append("Period: all the data.")
    if r.previous:
        lines.append(
            f"Compared with {r.previous.label} ({r.previous.start.isoformat()} to "
            f"{r.previous.last_day.isoformat()}); change % = (now − before) / before × 100; "
            "a sum over a period without rows is 0."
        )
    if r.filters:
        lines.append(
            "Only rows where " + " and ".join(describe_filter(f) for _, f in r.filters) + "."
        )
    if plan.grain:
        lines.append(f"One value per {plan.grain}.")
    if r.dimensions:
        lines.append("Grouped by " + ", ".join(d.label for d in r.dimensions) + ".")
    if plan.intent == "ranking":
        word = "highest" if plan.descending() else "lowest"
        lines.append(f"The {plan.row_limit()} with the {word} {r.metrics[0].name}.")
    if plan.intent == "share":
        lines.append("Share % = each value / the total of every group (shown or not) × 100.")
    for j in r.joins:
        pairs = ", ".join(f"{a} = {j.dataset}.{b}" for a, b in j.pairs)
        lines.append(f"{j.dataset} joined through the confirmed relationship {pairs}.")
    return lines


def _warnings(
    r: Resolved, rows: List[List[Any]], truncated: bool, columns: List[str], today: date
) -> List[str]:
    found: List[str] = []
    if r.window and r.time and r.window.end > today + timedelta(days=1):
        found.append(f"{r.window.label} is not over: it counts the data up to {today.isoformat()}.")
    if not rows:
        where = f" in {r.window.label}" if r.window else ""
        found.append(f"There is no data for {r.metrics[0].name}{where}.")
    elif not r.dimensions and not r.plan.grain:
        first = columns.index(r.metrics[0].name)
        if rows[0][first] is None:
            where = f" in {r.window.label}" if r.window else ""
            found.append(f"There is no data for {r.metrics[0].name}{where}.")
    if r.plan.intent == "ranking" and r.plan.limit and 0 < len(rows) < r.plan.limit:
        found.append(f"Only {len(rows)} have data, fewer than the {r.plan.limit} asked for.")
    if truncated:
        found.append(f"Only the first {len(rows)} rows are shown.")
    return found


def _unique_keys(rd: reader.Reader, r: Resolved) -> List[str]:
    """Each joined table's key still identifies one row; else a join would count rows twice.

    The relationship was confirmed on a profile; the data may have changed since.
    """
    checks: List[str] = []
    for i, j in enumerate(r.joins, start=1):
        keys = [b for _, b in j.pairs]
        rows, distinct = rd.nonnull_count(i, keys), rd.distinct_count(i, keys)
        if distinct < rows:
            raise Unsupported(
                f"{j.dataset}.{', '.join(keys)} no longer identifies one row ({rows - distinct} "
                "rows repeat a key): joining it would count rows twice. Check the relationship "
                "in Understand › Relationships."
            )
        checks.append(f"{j.dataset}: {', '.join(keys)} is unique")
    return checks


def enumerate_views(datasets: Sequence[str]) -> List[tuple[str, str]]:
    """``[("t0", base dataset), ("t1", first joined), …]``: the reader's view names."""
    return [(f"t{i}", d) for i, d in enumerate(datasets)]


def answer_plan(
    plan: AnalyticPlan, scope: Scope, trace: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """The answer to *plan*; raises an :class:`UnderstandError` saying why it cannot be given."""
    trace = trace if trace is not None else {}
    trace["plan"] = plan.model_dump(mode="json", exclude_none=True)
    resolved = resolve(plan, scope.vocabulary, today=scope.today, can_read_pii=scope.can_read_pii)
    trace["datasets"] = resolved.datasets
    if scope.allowed_datasets is not None:
        outside = sorted(set(resolved.datasets) - set(scope.allowed_datasets))
        if outside:
            raise Refused(
                f"This question reads {', '.join(outside)}, which is not a data product here: "
                "analysis reads only certified data products (ADR 0008)."
            )
    compiled = compile_plan(resolved)
    trace["sql"] = compiled.sql

    files = [reader.locate(scope.project_root, scope.env, d) for d in resolved.datasets]
    warnings: List[str] = []
    sources = []
    for f in files:
        known = scope.vocabulary.sources.get(f.name, {})
        if known.get("fingerprint") and known["fingerprint"] != f.fingerprint():
            warnings.append(f"{f.name} changed since it was last profiled; profile it again.")
        sources.append({"dataset": f.name, **known})

    started = time.monotonic()
    with reader.Reader(files) as rd:
        tables = {f"t{i}": set(cols) for i, cols in enumerate(rd.columns)}
        pii = {f"t{i}": scope.vocabulary.pii.get(d, set()) for i, d in enumerate(resolved.datasets)}
        checked = validate(
            compiled.sql,
            tables,
            pii=pii,
            can_read_pii=scope.can_read_pii,
            max_rows=plan.row_limit(),
            labels=dict(enumerate_views(resolved.datasets)),
        )
        checked.checks += _unique_keys(rd, resolved)
        trace["sql"] = checked.sql
        trace["checks"] = checked.checks
        names, raw, more = rd.select(checked.sql, checked.limit)
    duration_ms = int((time.monotonic() - started) * 1000)
    rows, cut = _rows(raw)
    truncated = more or cut

    columns = [dict(c) for c in compiled.columns]
    for c, name in zip(columns, names, strict=False):
        c["name"] = name
    warnings += _warnings(resolved, rows, truncated, names, scope.today)
    result_hash = digest(rows)
    trace.update(rows=len(rows), duration_ms=duration_ms, result_hash=result_hash)
    return {
        "status": "answered",
        "plan": trace["plan"],
        "result": {
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "truncated": truncated,
        },
        "chart": chart.choose(plan.intent, columns, rows),
        "explanation": _explain(resolved),
        "summary": None,
        "metrics": [
            {
                "name": m.name,
                "revision": m.revision,
                "formula": m.formula,
                "unit": m.body.get("unit"),
            }
            for m in resolved.metrics
        ],
        "period": resolved.window.to_dict() if resolved.window else None,
        "previous_period": resolved.previous.to_dict() if resolved.previous else None,
        "filters": [describe_filter(f) for _, f in resolved.filters],
        "dimensions": [d.label for d in resolved.dimensions],
        # Grouped or filtered by personal data: shown to this person, never sent to a model.
        "personal_data": any(
            scope.vocabulary.is_pii(ref.dataset, ref.column)
            for ref in resolved.dimensions + [r for r, _ in resolved.filters]
        ),
        "sources": sources,
        "query": {"sql": checked.sql, "checks": checked.checks},
        "warnings": warnings,
        "duration_ms": duration_ms,
        "hashes": {
            "plan": digest(trace["plan"]),
            "sql": digest(checked.sql),
            "result": result_hash,
        },
    }
