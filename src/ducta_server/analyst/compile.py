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

A resolved plan compiled to SQL by building a sqlglot tree (ADR 0002 §1).

No text is concatenated into SQL: identifiers are quoted identifier nodes, values are
literal nodes, and the shape comes from the plan's closed vocabulary. The tables are
the reader's views ``t0`` (the base) and ``t1``… (one per join).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from sqlglot import exp

from ducta_server.analyst.resolve import BASE_ALIAS, Ref, Resolved
from ducta_server.analyst.vocabulary import Metric
from ducta_server.understand import semantic

DIALECT = "duckdb"


@dataclass
class Compiled:
    sql: str
    #: One per output column: ``{"name", "role", "unit"?}``; role is ``dimension``,
    #: ``time``, ``metric``, ``previous``, ``change`` or ``share``.
    columns: List[Dict[str, Any]] = field(default_factory=list)


def _column(alias: str, column: str) -> exp.Column:
    return exp.column(column, table=alias, quoted=True)


def _ref(ref: Ref) -> exp.Column:
    return _column(ref.alias, ref.column)


def _name(label: str) -> exp.Column:
    """An output column, by its (quoted) name."""
    return exp.column(label, quoted=True)


def literal(value: Any) -> exp.Expr:
    if value is None:
        return exp.Null()
    if isinstance(value, bool):
        return exp.Boolean(this=value)
    if isinstance(value, (int, float)):
        return exp.Literal.number(value)
    return exp.Literal.string(str(value))


def condition(target: exp.Expr, op: str, value: Any) -> exp.Expr:
    """``target op value`` for one of the closed list of operators."""
    if op == "is_null":
        return exp.Is(this=target, expression=exp.Null())
    if op == "not_null":
        return exp.Not(this=exp.Is(this=target, expression=exp.Null()))
    if op in ("in", "not_in"):
        found = exp.In(this=target, expressions=[literal(v) for v in value])
        return found if op == "in" else exp.Not(this=found)
    compare = {
        "=": exp.EQ, "!=": exp.NEQ, "<": exp.LT, "<=": exp.LTE, ">": exp.GT, ">=": exp.GTE,
    }[op]  # fmt: skip
    return compare(this=target, expression=literal(value))


def _and(parts: List[exp.Expr]) -> Optional[exp.Expr]:
    return exp.and_(*parts) if parts else None


def _timestamp(ref: Ref) -> exp.Expr:
    return exp.TryCast(this=_ref(ref), to=exp.DataType.build("TIMESTAMP"))


def _in_window(r: Resolved, window: Any) -> List[exp.Expr]:
    if r.time is None or window is None:
        return []
    ts = _timestamp(r.time)
    return [
        exp.GTE(this=ts, expression=exp.cast(exp.Literal.string(window.start.isoformat()), "TIMESTAMP")),
        exp.LT(this=ts.copy(), expression=exp.cast(exp.Literal.string(window.end.isoformat()), "TIMESTAMP")),
    ]  # fmt: skip


def _simple(m: Metric, extra: List[exp.Expr]) -> exp.Expr:
    body = m.body
    conditions = [
        condition(_column(BASE_ALIAS, f["column"]), f["op"], f.get("value"))
        for f in body.get("filters", [])
    ] + [e.copy() for e in extra]
    when = _and(conditions)
    column = body.get("column")
    value: exp.Expr = _column(BASE_ALIAS, column) if column else exp.Literal.number(1)
    if when is not None:
        value = exp.Case(ifs=[exp.If(this=when, true=value)])
    aggregation = body["aggregation"]
    if aggregation == "count":
        if column is None and when is None:
            return exp.Count(this=exp.Star())
        return exp.Count(this=value)
    if aggregation == "count_distinct":
        return exp.Count(this=exp.Distinct(expressions=[value]))
    total = {"sum": exp.Sum, "avg": exp.Avg, "min": exp.Min, "max": exp.Max}[aggregation](
        this=value
    )
    if aggregation == "sum" and extra:
        # Compared periods: no rows in one of them is a sum of 0, not "unknown".
        return exp.Coalesce(this=total, expressions=[exp.Literal.number(0)])
    return total


def _metric(r: Resolved, m: Metric, extra: List[exp.Expr]) -> exp.Expr:
    if not m.body.get("expression"):
        return _simple(m, extra)

    def build(node: tuple) -> exp.Expr:
        if node[0] == "num":
            return exp.Literal.number(node[1])
        if node[0] == "metric":
            name = node[1]
            if name in r.simple:
                return _simple(r.simple[name], extra)
            return exp.Paren(
                this=build(semantic.parse_expression(r.derived[name].body["expression"]))
            )
        if node[0] == "neg":
            return exp.Neg(this=exp.Paren(this=build(node[1])))
        left, right = exp.Paren(this=build(node[1])), exp.Paren(this=build(node[2]))
        if node[0] == "/":
            return exp.Div(
                this=left, expression=exp.Nullif(this=right, expression=exp.Literal.number(0))
            )
        return {"+": exp.Add, "-": exp.Sub, "*": exp.Mul}[node[0]](this=left, expression=right)

    return build(semantic.parse_expression(m.body["expression"]))


def _change(current: exp.Expr, before: exp.Expr) -> exp.Expr:
    difference = exp.Paren(
        this=exp.Sub(this=exp.Paren(this=current), expression=exp.Paren(this=before))
    )
    ratio = exp.Div(
        this=difference,
        expression=exp.Nullif(this=exp.Paren(this=before.copy()), expression=exp.Literal.number(0)),
    )
    return exp.Mul(this=exp.Paren(this=ratio), expression=exp.Literal.number(100))  # fmt: skip


def compile_plan(r: Resolved) -> Compiled:
    plan = r.plan
    items: List[exp.Expr] = []
    columns: List[Dict[str, Any]] = []
    groups: List[exp.Expr] = []

    bucket: Optional[exp.Expr] = None
    if plan.grain and r.time is not None:
        bucket = exp.Cast(
            this=exp.TimestampTrunc(this=_timestamp(r.time), unit=exp.var(plan.grain.upper())),
            to=exp.DataType.build("DATE"),
        )
        items.append(exp.alias_(bucket, plan.grain, quoted=True))
        columns.append({"name": plan.grain, "role": "time"})
        groups.append(bucket.copy())
    for d in r.dimensions:
        items.append(exp.alias_(_ref(d), d.label, quoted=True))
        columns.append({"name": d.label, "role": "dimension"})
        groups.append(_ref(d))

    now = _in_window(r, r.window)
    before = _in_window(r, r.previous) if r.previous else []
    first_sort: Optional[str] = None
    change_name: Optional[str] = None
    for m in r.metrics:
        unit = m.body.get("unit")
        current = _metric(r, m, now if r.previous else [])
        items.append(exp.alias_(current, m.name, quoted=True))
        columns.append({"name": m.name, "role": "metric", "unit": unit})
        first_sort = first_sort or m.name
        if r.previous:
            earlier = _metric(r, m, before)
            items.append(exp.alias_(earlier, f"{m.name} (previous)", quoted=True))
            columns.append({"name": f"{m.name} (previous)", "role": "previous", "unit": unit})
            items.append(
                exp.alias_(
                    _change(current.copy(), earlier.copy()), f"{m.name} change %", quoted=True
                )
            )
            columns.append({"name": f"{m.name} change %", "role": "change", "unit": "%"})
            change_name = change_name or f"{m.name} change %"
        if plan.intent == "share":
            total = exp.Window(this=exp.Sum(this=current.copy()), partition_by=[])
            share = exp.Mul(
                this=exp.Paren(this=exp.Div(this=current.copy(), expression=exp.Nullif(this=total, expression=exp.Literal.number(0)))),
                expression=exp.Literal.number(100),
            )  # fmt: skip
            items.append(exp.alias_(share, f"{m.name} share %", quoted=True))
            columns.append({"name": f"{m.name} share %", "role": "share", "unit": "%"})

    query = exp.select(*items).from_(exp.table_("t0", alias=BASE_ALIAS))
    for i, j in enumerate(r.joins, start=1):
        on = _and([
            exp.EQ(
                this=exp.Trim(this=exp.cast(_column(j.parent_alias, a), "VARCHAR")),
                expression=exp.Trim(this=exp.cast(_column(j.alias, b), "VARCHAR")),
            )
            for a, b in j.pairs
        ])  # fmt: skip
        query = query.join(exp.table_(f"t{i}", alias=j.alias), on=on, join_type="left")

    where: List[exp.Expr] = [condition(_ref(ref), f["op"], f.get("value")) for ref, f in r.filters]
    if r.window is not None and r.time is not None:
        span = type(r.window)(
            min(r.window.start, r.previous.start) if r.previous else r.window.start,
            max(r.window.end, r.previous.end) if r.previous else r.window.end,
        )
        where.extend(_in_window(r, span))
    if where:
        query = query.where(_and(where))
    if groups:
        query = query.group_by(*groups)

    order: List[exp.Expr] = []
    descending = plan.descending()
    if bucket is not None:
        order.append(exp.Ordered(this=_name(plan.grain or ""), desc=False))
    if plan.sort_by == "dimension" and r.dimensions:
        order.append(exp.Ordered(this=_name(r.dimensions[0].label), desc=descending))
    elif plan.sort_by == "change" and change_name:
        order.append(exp.Ordered(this=_name(change_name), desc=descending, nulls_first=False))
    elif r.dimensions and bucket is None and first_sort:
        order.append(exp.Ordered(this=_name(first_sort), desc=descending, nulls_first=False))
    # Ties break by the dimensions, so the same question always gives the same rows.
    ordered = {o.this.name for o in order}
    order += [
        exp.Ordered(this=_name(d.label), desc=False) for d in r.dimensions if d.label not in ordered
    ]
    if order:
        query = query.order_by(*order)
    query = query.limit(plan.row_limit())
    return Compiled(sql=query.sql(dialect=DIALECT), columns=columns)
