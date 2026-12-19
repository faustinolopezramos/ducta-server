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

Each declarative step said in one plain sentence, without a model: what Ducta's CLI and
any interface built on Ducta show a person who reviews a pipeline.
"""

from __future__ import annotations

from typing import Any, List, Sequence


def _names(value: Any) -> str:
    items = [value] if isinstance(value, str) else list(value or [])
    items = [str(i) for i in items]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _pairs(mapping: Any, joiner: str) -> str:
    if not isinstance(mapping, dict):
        return str(mapping)
    return _names([f"{k}{joiner}{v}" for k, v in mapping.items()])


def sentence(op: str, arg: Any) -> str:
    """One step, said for a person."""
    spec = arg if isinstance(arg, dict) else {}
    if op == "select":
        return f"Keep only the columns {_names(arg)}."
    if op == "drop":
        return f"Remove the columns {_names(arg)}."
    if op == "rename":
        return f"Rename {_pairs(arg, ' to ')}."
    if op == "cast":
        return f"Treat {_pairs(arg, ' as ')}."
    if op == "filter":
        conditions = arg if isinstance(arg, list) else [arg]
        return f"Keep the rows where {' and '.join(str(c) for c in conditions)}."
    if op == "derive":
        return f"Calculate {_pairs(arg, ' = ')}."
    if op == "fill_nulls":
        return f"Where a value is missing, use {_pairs(arg, ': ')}."
    if op in ("join", "lookup"):
        on = spec.get("on")
        keys = _pairs(on, " with ") if isinstance(on, dict) else _names(on)
        cols = spec.get("columns")
        brings = (
            f", bringing {_names(list(cols) if isinstance(cols, dict) else cols)}" if cols else ""
        )
        how = {"inner": "keeping only matches", "left": "keeping every row",
               "right": f"keeping every row of {spec.get('with')}",
               "full": "keeping every row of both"}.get(str(spec.get("how", "left" if op == "lookup" else "inner")), "")  # fmt: skip
        return f"Match each row with {spec.get('with')} by {keys}{brings} ({how})."
    if op == "aggregate":
        by = spec.get("by")
        per = f" per {_names(by)}" if by else ""
        return f"Summarise{per}: {_pairs(spec.get('measures'), ' = ')}."
    if op == "deduplicate":
        dedup_keys = spec.get("keys") if isinstance(arg, dict) else arg
        order = spec.get("order_by")
        which = f", keeping the first by {_names(order)}" if order else ""
        return f"Keep one row per {_names(dedup_keys)}{which}."
    if op == "union":
        others = spec.get("with") if isinstance(arg, dict) else arg
        return f"Add the rows of {_names(others)}."
    if op == "pivot":
        return (
            f"Turn the values {_names(spec.get('values'))} of {spec.get('column')} into columns "
            f"({spec.get('value', 'count(*)')}), one row per {_names(spec.get('index'))}."
        )
    if op == "unpivot":
        return (
            f"Turn the columns {_names(spec.get('columns'))} into rows of "
            f"{spec.get('name', 'attribute')} and {spec.get('value', 'value')}."
        )
    if op == "window":
        per = f" per {_names(spec.get('partition_by'))}" if spec.get("partition_by") else ""
        order = f" in order of {_names(spec.get('order_by'))}" if spec.get("order_by") else ""
        return f"Calculate {spec.get('column')} = {spec.get('function')}{per}{order}."
    if op == "split":
        return (
            f"Split {spec.get('column')} at '{spec.get('separator', ',')}' into "
            f"{_names(spec.get('into'))}."
        )
    if op == "merge":
        return f"Join {_names(spec.get('columns'))} into {spec.get('into')}."
    if op == "scd2":
        return (
            f"Keep the history of {_names(spec.get('tracked'))} per {_names(spec.get('keys'))} "
            f"against {spec.get('current')}: a change closes the current row and opens a new one."
        )
    return f"{op}: {arg}"


def describe_stages(steps: Sequence[Any]) -> List[str]:
    """Every step of *steps*, said for a person (without checking them)."""
    out = []
    for step in steps:
        if isinstance(step, dict) and len(step) == 1:
            ((op, arg),) = step.items()
            out.append(sentence(str(op), arg))
        else:
            out.append(str(step))
    return out
