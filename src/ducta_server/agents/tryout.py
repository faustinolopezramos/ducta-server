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

"Try with real data": the result an intent describes, computed on the project's own rows
before anything is built, for the person who has to say whether it is the one they want.

The computation is the one the code derives from the intent (:mod:`~.skeleton`); no model
takes part and nothing is written. The rows stay on the server: they go to the person who
asked, never to a model.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

#: The most rows read of each source: the whole of a small one, a sample of a large one.
MAX_ROWS = 20_000


def names_used(recipe: Any, intent: Any) -> set[str]:
    """The columns whose values reach the result: read, compared, joined or shown."""
    from ducta_server.server.services.data_access import names_in

    return names_in(
        [recipe.filters, recipe.derive, recipe.measures, recipe.top, list(intent.grain),
         list(intent.columns), [j["on"] for j in recipe.joins]]
    )  # fmt: skip


def concerns(intent: Any, frame: Any) -> List[str]:
    """What the real rows do that the intent says they never do."""
    out: List[str] = []
    for name, spec in intent.columns.items():
        if name not in frame.columns:
            continue
        column = frame[name]
        empty = int(column.isna().sum())
        if spec.not_null and empty:
            out.append(f"{name} is empty in {empty} row(s), and the result says it never is")
        values = column.dropna()
        for limit, broken, words in (
            (spec.min, lambda v, m: v < m, "below"),
            (spec.max, lambda v, m: v > m, "above"),
        ):
            if limit is None:
                continue
            try:
                wrong = int(broken(values, limit).sum())
            except TypeError:
                continue
            if wrong:
                out.append(f"{name} is {words} {limit:g} in {wrong} row(s)")
    return out


def try_intent(
    root: Path,
    env: str,
    intent: Any,
    request: str = "",
    relations: Optional[List[Dict[str, Any]]] = None,
    *,
    rows: int = 20,
    allow: Any = None,
) -> Dict[str, Any]:
    """The first *rows* of *intent*'s result on the real sources. ``allow(names)`` raises
    when the person may not see one of those columns."""
    from ducta import run_on_pandas

    from ducta_server.agents.skeleton import solve, steps_of
    from ducta_server.connect.columns import jsonable
    from ducta_server.data.locate import locate_dataset
    from ducta_server.data.query.reader import QueryReader
    from ducta_server.design.describe import describe_stages

    found = solve(intent, request, relations)
    if found is None:
        return {
            "ok": False,
            "reason": "The examples do not say how to compute this result on their own. Check "
            "that each example's result follows from its rows; if it does, approve and the "
            "model writes the steps.",
        }
    recipe = found.recipe
    if allow is not None:
        allow(names_used(recipe, intent))
    frames: Dict[str, Any] = {}
    read: List[Dict[str, Any]] = []
    for param in _first(recipe.main, intent.inputs):
        dataset = intent.inputs[param]
        with QueryReader([locate_dataset(Path(root), env, dataset)]) as reader:
            total = reader.count()
            frames[param] = reader.sample(MAX_ROWS, 0, total)
        read.append({"dataset": dataset, "rows": int(len(frames[param])), "total": int(total)})
    steps = steps_of(recipe, intent)
    try:
        result = run_on_pandas(steps, frames)
    except Exception as e:  # noqa: BLE001 — real rows may break what the examples allow
        return {"ok": False, "reason": f"The real rows could not be computed: {str(e)[:400]}"}
    head = result.sort_values(list(intent.grain)) if intent.grain else result
    return {
        "ok": True,
        "columns": [str(c) for c in result.columns],
        "rows": [{str(k): _shown(intent, str(k), jsonable(v)) for k, v in r.items()} for r in head.head(rows).to_dict("records")],
        "total": int(len(result)),
        "sources": read,
        "sampled": any(s["rows"] < s["total"] for s in read),
        "steps": describe_stages(steps),
        "assumptions": found.assumptions,
        "concerns": concerns(intent, result),
    }  # fmt: skip


def _shown(intent: Any, column: str, value: Any) -> Any:
    """A date as a date: pandas gives it back with a time at midnight."""
    spec = intent.columns.get(column)
    if spec is not None and str(spec.type).lower() == "date" and isinstance(value, str):
        return value[:10]
    return value


def _first(main: str, inputs: Iterable[str]) -> List[str]:
    return [main, *(p for p in inputs if p != main)]
