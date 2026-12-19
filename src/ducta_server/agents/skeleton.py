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

The shape of a pipeline, made by code. Most requests are a few operations in one order:
join the inputs, keep some rows, drop the repeated ones, derive the columns of the grain,
add up, keep the top ones. A :class:`Recipe` holds just those choices; :func:`plan_of`
turns it into the pipelines, nodes and steps, with names nobody uses.

:func:`solve` fills the recipe without a model: it tries the choices the intent allows on
the intent's own examples and keeps the one that gives their rows and that the request's
words support. What the examples do not settle is said in ``assumptions``, for the person
who approves the design. When it finds none, a model fills the recipe
(:mod:`ducta_server.agents.specialists`): a handful of fields, not a whole plan.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

#: Most inputs the recipe joins, and most combinations :func:`solve` tries.
MAX_INPUTS = 3
MAX_TRIES = 600


@dataclass(frozen=True)
class Recipe:
    """The choices of a pipeline. Every field but ``main`` may be empty."""

    #: The input parameter each row starts from.
    main: str
    #: ``{"with": param, "on": {left: right}, "how": ..., "columns": [...]}``.
    joins: Tuple[Dict[str, Any], ...] = ()
    filters: Tuple[str, ...] = ()
    #: The columns that make two rows the same one.
    unique: Tuple[str, ...] = ()
    #: Which of those rows stays, e.g. ``["updated_at desc"]``; empty: any of them.
    keep: Tuple[str, ...] = ()
    derive: Dict[str, str] = field(default_factory=dict)
    #: ``{column: aggregate}``; empty: the rows are kept as they are.
    measures: Dict[str, str] = field(default_factory=dict)
    #: ``{"n": 3, "order_by": ["total desc"]}``.
    top: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Recipe":
        """A recipe from a model's JSON; raises ``ValueError`` saying what is wrong."""
        if not isinstance(data, dict):
            raise ValueError("the answer is not a JSON object")
        unknown = sorted(set(data) - set(cls.__dataclass_fields__))
        if unknown:
            raise ValueError(
                f"unknown field(s) {', '.join(unknown)}: use only "
                f"{', '.join(cls.__dataclass_fields__)}"
            )

        def listed(key: str) -> Tuple[Any, ...]:
            value = data.get(key) or []
            if isinstance(value, (str, dict)):
                value = [value]
            if not isinstance(value, list):
                raise ValueError(f"`{key}` is a list")
            return tuple(value)

        def mapped(key: str) -> Dict[str, Any]:
            value = data.get(key) or {}
            if not isinstance(value, dict):
                raise ValueError(f"`{key}` is an object")
            return dict(value)

        joins = listed("joins")
        if not all(isinstance(j, dict) and j.get("with") and j.get("on") for j in joins):
            raise ValueError("each of `joins` needs `with` and `on`")
        top = mapped("top")
        if top:
            order = top.get("order_by")
            order = [order] if isinstance(order, str) else order
            if not str(top.get("n", "")).isdigit() or not order:
                raise ValueError("`top` needs `n` (a number) and `order_by`")
            top = {"n": int(top["n"]), "order_by": [str(o) for o in order]}
        return cls(
            main=str(data.get("main") or ""),
            joins=tuple(dict(j) for j in joins),
            filters=tuple(str(f) for f in listed("filters")),
            unique=tuple(str(c) for c in listed("unique")),
            keep=tuple(str(c) for c in listed("keep")),
            derive={str(k): str(v) for k, v in mapped("derive").items()},
            measures={str(k): str(v) for k, v in mapped("measures").items()},
            top=top,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "main": self.main,
            "joins": [dict(j) for j in self.joins],
            "filters": list(self.filters),
            "unique": list(self.unique),
            "keep": list(self.keep),
            "derive": dict(self.derive),
            "measures": dict(self.measures),
            "top": dict(self.top),
        }


# ── a recipe as steps and as a plan ─────────────────────────────────────────


def prepare_steps(recipe: Recipe) -> List[Dict[str, Any]]:
    """The rows that count, with the columns to group by. Repeated rows go first, so a
    later step never adds one up twice."""
    steps: List[Dict[str, Any]] = []
    if recipe.unique:
        order = {"order_by": list(recipe.keep)} if recipe.keep else {}
        steps.append({"deduplicate": {"keys": list(recipe.unique), **order}})
    for j in recipe.joins:
        steps.append({"join": {"how": "left", **j}})
    if recipe.filters:
        steps.append({"filter": list(recipe.filters)})
    if recipe.derive:
        steps.append({"derive": dict(recipe.derive)})
    return steps


_RANK = "row_rank"


def result_steps(
    recipe: Recipe, grain: Sequence[str], columns: Sequence[str]
) -> List[Dict[str, Any]]:
    """One row per grain with exactly *columns*."""
    steps: List[Dict[str, Any]] = []
    if recipe.measures:
        steps.append({"aggregate": {"by": list(grain), "measures": dict(recipe.measures)}})
    if recipe.top:
        steps.append({"window": {"column": _RANK, "function": "row_number()",
                                 "order_by": [*recipe.top["order_by"], *grain]}})  # fmt: skip
        steps.append({"filter": [f"{_RANK} <= {int(recipe.top['n'])}"]})
    if not recipe.measures or recipe.top or list(columns) != [*grain, *recipe.measures]:
        steps.append({"select": list(columns)})
    return steps


def steps_of(recipe: Recipe, intent: Any) -> List[Dict[str, Any]]:
    return prepare_steps(recipe) + result_steps(recipe, intent.grain, list(intent.columns))


def supported(intent: Any) -> bool:
    """Whether the recipe can say *intent* at all (a batch table with no run window)."""
    return bool(
        intent is not None
        and intent.type == "batch"
        and not intent.requires_dates
        and not intent.stream
        and not intent.ml_stage
        and 1 <= len(intent.inputs) <= MAX_INPUTS
        and intent.examples
        and intent.columns
    )


def _free(name: str, taken: Set[str]) -> str:
    n, out = 2, name
    while out in taken:
        out = f"{name}_{n}"
        n += 1
    return out


def plan_of(recipe: Recipe, intent: Any, *, nodes: Set[str], pipelines: Set[str],
            datasets: Set[str]) -> Dict[str, Any]:  # fmt: skip
    """The stage plan of *recipe*: one pipeline, with a node that prepares the rows and one
    that writes the result (a single node when there is nothing to prepare or to add up)."""
    short = re.sub(r"[^A-Za-z0-9_]+", "_", intent.name).strip("_") or "result"
    prepare, result = (
        prepare_steps(recipe),
        result_steps(recipe, intent.grain, list(intent.columns)),
    )
    used = [recipe.main, *(str(j["with"]) for j in recipe.joins)]
    inputs = {p: intent.inputs[p] for p in dict.fromkeys(used) if p in intent.inputs}
    body: Dict[str, Any] = {}
    made: Dict[str, Any] = {}
    last = _free(short, nodes)
    if prepare and recipe.measures:
        parts = intent.produces.split(".")
        layer = "silver" if parts[0] in ("silver", "gold", "ml") else parts[0]
        domain = parts[1] if len(parts) == 3 else "agents"
        between = _free(f"{layer}.{domain}.{short}_rows", datasets)
        first = _free(f"{short}_rows", nodes | {last})
        body[first] = {
            "description": f"The rows of {', '.join(inputs.values())} that count",
            "inputs": inputs, "outputs": [between], "steps": prepare,
        }  # fmt: skip
        made[between] = {"description": f"The rows {intent.produces} adds up"}
        body[last] = {"description": _sentence(intent), "inputs": {"rows": between},
                      "outputs": [intent.produces], "steps": result}  # fmt: skip
    else:
        body[last] = {"description": _sentence(intent), "inputs": inputs,
                      "outputs": [intent.produces], "steps": prepare + result}  # fmt: skip
    made[intent.produces] = {"description": _sentence(intent)}
    return {
        "pipelines": {_free(short, pipelines): {"description": _sentence(intent), "nodes": body}},
        "datasets": made,
    }


def _sentence(intent: Any) -> str:
    text = " ".join(str(intent.want or intent.name).split())
    return text if len(text) <= 140 else text[:137].rstrip() + "..."


def blueprint_of_plan(plan: Dict[str, Any], intent: Any, assumptions: List[str]) -> Dict[str, Any]:
    """The design a plan follows: the same nodes without their steps."""
    return {
        "name": intent.name,
        "goal": _sentence(intent),
        "assumptions": list(assumptions),
        "datasets": dict(plan["datasets"]),
        "pipelines": {
            p: {
                "description": spec["description"],
                "nodes": {
                    n: {k: v for k, v in node.items() if k != "steps"}
                    for n, node in spec["nodes"].items()
                },
            }
            for p, spec in plan["pipelines"].items()
        },
    }


# ── what the words ask for ──────────────────────────────────────────────────

_UNIQUE_WORDS = re.compile(
    r"\b(duplicat\w*|repeat\w*|de-?dup\w*|unique\s+(?:orders?|rows?|records?)|duplicad\w*|repetid\w*)\b"
)
_DISTINCT_WORDS = re.compile(r"\b(different|distinct|unique|distint\w+|diferentes|únic\w+)\b")
_NOT_BEFORE = re.compile(
    r"\b(not|no|without|except|excluding|exclude|ignor\w+|sin|excepto|salvo)\b[^.,;]{0,24}$"
)
_NUMBER = r"(-?\d+(?:\.\d+)?)"
_COMPARE = (
    (re.compile(rf"\b(?:at least|no less than|al menos|como mínimo)\s+{_NUMBER}"), ">="),
    (re.compile(rf"\b(?:at most|no more than|up to|como máximo|hasta)\s+{_NUMBER}"), "<="),
    (re.compile(rf"\b(?:above|over|greater than|more than|higher than|mayor(?:es)? (?:a|que|de)|más de)\s+{_NUMBER}"), ">"),
    (re.compile(rf"\b(?:below|under|less than|lower than|menor(?:es)? (?:a|que|de)|menos de)\s+{_NUMBER}"), "<"),
)  # fmt: skip
_TOP = (
    re.compile(r"\btop\s+(\d+)\b"),
    re.compile(r"\b(\d+)\s+(?:\w+\s+){0,4}?(?:with the |con (?:el|la|los|las) )?"
               r"(?:highest|largest|biggest|most|best|mayor\w*|más)\b"),
)  # fmt: skip
_BOTTOM = re.compile(
    r"\b(\d+)\s+(?:\w+\s+){0,4}?(?:with the |con (?:el|la|los|las) )?(?:lowest|smallest|least|fewest|menor\w*|menos)\b"
)
_KIND_WORDS = {
    "count": {"count", "number", "num", "orders", "quantity", "cantidad", "numero", "n", "how"},
    "sum": {"total", "sum", "revenue", "sales", "amount", "suma", "ingresos", "ventas"},
    "avg": {"avg", "average", "mean", "promedio", "media"},
    "min": {"min", "minimum", "lowest", "first", "earliest", "minimo", "primera", "primer"},
    "max": {"max", "maximum", "highest", "last", "latest", "maximo", "ultima", "ultimo"},
}
_YEAR = re.compile(r"(?<![\d.-])((?:19|20)\d{2})(?![\d-])")
_LATEST = re.compile(
    r"\b(latest|most recent|newest|current|last|últim[oa]s?|más recientes?|actual)\b"
)
_EARLIEST = re.compile(r"\b(earliest|oldest|first|primer[oa]?|más antigu[oa])\b")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _words(text: str) -> Set[str]:
    return set(re.findall(r"[a-záéíóúñ0-9]+", text.lower()))


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


@dataclass
class _Column:
    name: str
    values: List[Any]

    @property
    def number(self) -> bool:
        return bool(self.values) and all(_is_number(v) for v in self.values)

    @property
    def dated(self) -> bool:
        return bool(self.values) and all(_DATE.match(str(v)) for v in self.values)

    @property
    def identity(self) -> bool:
        return bool(re.search(r"(^|_)(id|key|code|number|no)$", self.name.lower()))


def _columns(intent: Any, param: str) -> Dict[str, _Column]:
    names: Dict[str, List[Any]] = {}
    for ex in intent.examples:
        for row in intent.rows_given(ex, param):
            for k, v in row.items():
                names.setdefault(k, [])
                if v is not None:
                    names[k].append(v)
    return {k: _Column(k, v) for k, v in names.items()}


# ── the choices ─────────────────────────────────────────────────────────────


@dataclass
class _Choice:
    """One value of one part of the recipe, with what it is worth."""

    value: Any
    score: float = 0.0


def _join_choices(
    intent: Any, main: str, sources: Dict[str, Dict[str, _Column]], relations: List[Dict[str, Any]]
) -> Optional[Tuple[Dict[str, Any], ...]]:
    """How the other inputs join *main*: by a known relationship, else by a shared name."""
    out: List[Dict[str, Any]] = []
    have = set(sources[main])
    for param in (p for p in sources if p != main):
        right = set(sources[param])
        on: Dict[str, str] = {}
        for r in relations:
            ends = {intent.inputs.get(main): "left", intent.inputs[param]: "right"}
            a, b = ends.get(r.get("from_dataset")), ends.get(r.get("to_dataset"))
            if {a, b} == {"left", "right"}:
                left, other = (r["from_column"], r["to_column"]) if a == "left" else (r["to_column"], r["from_column"])  # fmt: skip
                if left in have and other in right:
                    on = {left: other}
                    break
        if not on:
            shared = sorted(have & right, key=lambda c: (not sources[param][c].identity, c))
            if not shared:
                return None
            on = {shared[0]: shared[0]}
        brought = sorted(right - have)
        if not brought:
            return None
        out.append({"with": param, "on": on, "columns": brought})
        have |= right
    return tuple(out)


def _rows_from(
    intent: Any, sources: Dict[str, Dict[str, _Column]], relations: List[Dict[str, Any]]
) -> List[Tuple[str, Tuple[Dict[str, Any], ...]]]:
    """Where each row starts and what is joined to it: nothing, when one input is enough
    (a draft often lists inputs its result does not need), else every other input."""
    out: List[Tuple[str, Tuple[Dict[str, Any], ...]]] = [(main, ()) for main in sources]
    if len(sources) > 1:
        for main in sources:
            joins = _join_choices(intent, main, sources, relations)
            if joins:
                out.append((main, joins))
    return out


def _filter_choices(text: str, columns: Dict[str, _Column]) -> List[_Choice]:
    """The conditions the words name: a value of a column ("paid"), or a limit."""
    found: List[Tuple[str, str]] = []
    for col in columns.values():
        if col.number or col.dated or col.identity:
            continue
        for value in sorted({str(v) for v in col.values}):
            hit = re.search(rf"\b{re.escape(value.lower())}\b", text)
            if not hit or len(value) < 3:
                continue
            quoted = value.replace("'", "''")
            denied = bool(_NOT_BEFORE.search(text[: hit.start()]))
            found.append((col.name, f"{col.name} {'<>' if denied else '='} '{quoted}'"))
    for pattern, sign in _COMPARE:
        for hit in pattern.finditer(text):
            numeric = [c for c in columns.values() if c.number and not c.identity]
            named = [c for c in numeric if _words(c.name.replace("_", " ")) & _words(text)]
            # The column named nearest before the limit ("an amount above 50").
            before = text[: hit.start()]
            named.sort(
                key=lambda c: -max(before.rfind(w) for w in _words(c.name.replace("_", " ")))
            )
            for c in (named or numeric)[:1]:
                found.append((c.name, f"{c.name} {sign} {hit.group(1)}"))
    for hit in _YEAR.finditer(text):
        for c in [c for c in columns.values() if c.dated][:1]:
            found.append((c.name, f"substr(cast({c.name} as text), 1, 4) = '{hit.group(1)}'"))
    conditions = tuple(dict.fromkeys(f for _, f in found))
    out = [_Choice((), -2.0 * len(conditions))]
    if conditions:
        out.insert(0, _Choice(conditions, 2.0))
        if len(conditions) > 1:
            out += [_Choice((c,), -1.0) for c in conditions]
    return out


def _unique_choices(text: str, columns: Dict[str, _Column], grain: Sequence[str]) -> List[_Choice]:
    """Which rows are one and the same, as ``(columns, which one stays)``."""
    asked = bool(_UNIQUE_WORDS.search(text))
    every = tuple(columns)
    keys = [c.name for c in columns.values() if c.identity]
    out = [_Choice(((), ()), -4.0 if asked else 0.5), _Choice((every, ()), 1.0 if asked else -1.0)]
    # One identifier says which row repeats, e.g. "without duplicate orders" → order_id.
    for k in keys[:3]:
        stem = re.sub(r"_?(id|key|code|number|no)$", "", k.lower())
        near = asked and stem and re.search(rf"(?:duplicat\w*|repeat\w*|unique)\s+{stem}", text)
        out.append(_Choice(((k,), ()), 1.5 if near else -1.5))
    # "The latest address of each client": the newest of the rows that share the grain.
    if grain and set(grain) <= set(columns):
        for words, way in ((_LATEST, "desc"), (_EARLIEST, "asc")):
            if words.search(text):
                out += [_Choice((tuple(grain), (f"{c.name} {way}",)), 1.5)
                        for c in columns.values() if c.dated]  # fmt: skip
    return out


_PERIODS = {
    "month": ("substr(cast({c} as text), 1, 7)", "cast(date_trunc('month', cast({c} as date)) as date)"),
    "year": ("cast(substr(cast({c} as text), 1, 4) as integer)", "substr(cast({c} as text), 1, 4)"),
    "day": ("substr(cast({c} as text), 1, 10)", "cast({c} as date)"),
    "quarter": ("cast(date_trunc('quarter', cast({c} as date)) as date)",),
    "week": ("cast(date_trunc('week', cast({c} as date)) as date)",),
}  # fmt: skip
_PERIOD_NAMES = {"mes": "month", "año": "year", "anio": "year", "ano": "year", "dia": "day",
                 "día": "day", "date": "day", "fecha": "day", "semana": "week", "trimestre": "quarter"}  # fmt: skip


def _derive_choices(name: str, columns: Dict[str, _Column]) -> List[_Choice]:
    """How a grain column no input has may be computed: the period of a date."""
    words = _words(name.replace("_", " "))
    period = next((p for p in _PERIODS if p in words), None) or next(
        (_PERIOD_NAMES[w] for w in sorted(words) if w in _PERIOD_NAMES), None
    )
    dated = [c for c in columns.values() if c.dated]
    out: List[_Choice] = []
    for period_name, forms in _PERIODS.items():
        if period is not None and period_name != period:
            continue
        for c, (i, form) in itertools.product(dated, enumerate(forms)):
            out.append(_Choice(form.format(c=c.name), -0.1 * i))
    return out


def _grain_choices(
    intent: Any, known: Dict[str, _Column], text: str
) -> List[List[Tuple[str, _Choice]]]:
    """The ways to compute each column of the grain that is not simply there. One that is
    may still be a period under the date's own name: ``order_date: 2023-01-01`` for a month
    whose rows are of the 15th and the 20th."""
    from ducta_server.intent.verify import day_of, normalize

    out: List[List[Tuple[str, _Choice]]] = []
    for g in intent.grain:
        if g not in known:
            out.append([(g, c) for c in _derive_choices(g, known)])
        elif known[g].dated:
            given = {
                str(day_of(normalize(row.get(g))))
                for ex in intent.examples
                for rows in ex.given.values()
                for row in rows
            }
            wanted = {str(day_of(normalize(r.get(g)))) for ex in intent.examples for r in ex.expect}
            if wanted - given:
                said = _words(text)
                period = next((p for p in _PERIODS if p in said), None) or next(
                    (_PERIOD_NAMES[w] for w in sorted(said) if w in _PERIOD_NAMES), "month"
                )
                out.append([(g, c) for c in _derive_choices(period, {g: known[g]})])
    return out


def unasked_duplicates(steps: List[Any], text: str) -> List[Any]:
    """*steps* without the ``deduplicate`` ones, when the words ask for nothing of the kind.
    It drops rows in silence, and examples seldom have a repeated one to show it."""
    words = " ".join(text.lower().split())
    if any(w.search(words) for w in (_UNIQUE_WORDS, _DISTINCT_WORDS, _LATEST, _EARLIEST)):
        return steps
    return [s for s in steps if not (isinstance(s, dict) and "deduplicate" in s)]


def _measure_choices(
    name: str, text: str, columns: Dict[str, _Column], grain: Sequence[str]
) -> List[_Choice]:
    """Every aggregate that could be *name*, best first by what the names say. A column of
    the grain is the same in every row of its group: adding it up or counting it is never
    what is asked."""
    columns = {k: c for k, c in columns.items() if k not in grain}
    words = _words(name.replace("_", " "))
    distinct = bool(_DISTINCT_WORDS.search(text))
    said = {k: 2.0 for k, names in _KIND_WORDS.items() if words & names}
    if "avg" in said or "min" in said or "max" in said:
        said.pop("sum", None)
        said.pop("count", None)
    if "sum" in said and "count" in said:
        # "total_orders", "order_amount": the noun decides.
        said.pop("sum" if not words & {"amount", "revenue", "sales"} else "count")
    about = _words(text)

    def worth(kind: str, *cols: str) -> float:
        score = said.get(kind, 0.0 if said else 0.5)
        for c in cols:
            parts = _words(c.replace("_", " "))
            score += 1.0 * bool(parts & words) + 0.4 * bool(parts & about)
        return score

    out = [_Choice("count(*)", worth("count"))]
    numbers = [c.name for c in columns.values() if c.number and not c.identity]
    for c in columns.values():
        if c.identity or not (c.number or c.dated):
            stem = _words(re.sub(r"_?(id|key|code)$", "", c.name.lower()).replace("_", " "))
            plural = {w.rstrip("s") for w in words}
            near = bool({s.rstrip("s") for s in stem} & plural)
            out.append(_Choice(f"count(distinct {c.name})",
                               said.get("count", 0.5) + (2.5 if distinct else -1.0) + 1.0 * near))  # fmt: skip
    for n in numbers:
        out += [_Choice(f"{k}({n})", worth(k, n)) for k in ("sum", "avg", "min", "max")]
    for d in (c.name for c in columns.values() if c.dated):
        out += [_Choice(f"{k}({d})", worth(k, d)) for k in ("min", "max")]
    times = bool(
        re.search(r"\b(times|multiplied|multiply|product of|por|multiplicad\w+)\b|[*×]", text)
    )
    for a, b in itertools.combinations(numbers, 2):
        both = all(re.search(rf"\b{re.escape(c)}\b|\b{re.escape(c.replace('_', ' '))}\b", text) for c in (a, b))  # fmt: skip
        out.append(
            _Choice(f"sum({a} * {b})", said.get("sum", 0.5) + (3.0 if times and both else -1.5))
        )
    # A figure that fits by coincidence is not the one: "customer_count" is never a maximum,
    # and a name that says no operation must at least name the column.
    kinds = {k for k, names in _KIND_WORDS.items() if words & names}
    out = [c for c in out if c.value.split("(")[0] in kinds or (not kinds and c.score >= 1.0)
           or (not kinds and c.value == "count(*)")]  # fmt: skip
    return sorted(out, key=lambda c: -c.score)


def _top_choices(text: str, measures: Sequence[str]) -> List[Dict[str, Any]]:
    for patterns, way in (((_BOTTOM,), "asc"), (_TOP, "desc")):
        for pattern in patterns:
            hit = pattern.search(text)
            if hit:
                return [{"n": int(hit.group(1)), "order_by": [f"{m} {way}"]} for m in measures]
    return []


# ── finding the recipe ──────────────────────────────────────────────────────


@dataclass
class Solution:
    recipe: Recipe
    score: float
    assumptions: List[str] = field(default_factory=list)
    #: ``{column: another aggregate}`` the examples fit as well and the words do not rule out.
    open: Dict[str, str] = field(default_factory=dict)


def _frames(intent: Any, columns: Dict[str, List[str]]) -> List[Dict[str, Any]]:
    import pandas as pd

    return [
        {p: pd.DataFrame(intent.rows_given(ex, p), columns=columns[p]) for p in intent.inputs}
        for ex in intent.examples
    ]


def _run(
    steps: List[Dict[str, Any]], frames: Dict[str, Any], main: str
) -> Optional[List[Dict[str, Any]]]:
    from ducta import run_on_pandas

    from ducta_server.intent.verify import normalize

    ordered = {
        main: frames[main],
        **{k: v for k, v in frames.items() if k != main and len(v.columns)},
    }
    try:
        out = run_on_pandas(steps, ordered)
    except Exception:  # noqa: BLE001 — a choice that does not compute is not the one
        return None
    return [{str(k): normalize(v) for k, v in r.items()} for r in out.to_dict("records")]


def _fits(expected: List[Dict[str, Any]], rows: List[Dict[str, Any]], names: Dict[str, str],
          tolerances: Dict[str, Optional[float]]) -> bool:  # fmt: skip
    """Whether *rows* (with *names*: result column → column of the row) are *expected*,
    all of them and no other."""
    from ducta_server.intent.verify import match_rows, normalize

    if len(expected) != len(rows):
        return False
    seen = [{c: r.get(src) for c, src in names.items()} for r in rows]
    wanted = [{k: normalize(v) for k, v in e.items() if k in names} for e in expected]
    return not match_rows(wanted, seen, tolerances)[0]


def solve(
    intent: Any, request: str = "", relations: Optional[List[Dict[str, Any]]] = None
) -> Optional[Solution]:
    """The recipe that gives every example of *intent* and fits the request's words best,
    or ``None``: then a model fills it. Nothing here reads data or calls a model."""
    if not supported(intent):
        return None
    text = " ".join(f"{request} . {intent.want}".lower().split())
    # An input no example gives a row of takes no part in them.
    sources = {p: c for p in intent.inputs if (c := _columns(intent, p))}
    if not sources:
        return None
    names = {p: list(sources.get(p, {})) for p in intent.inputs}
    frames = _frames(intent, names)
    tolerances = {n: s.tolerance for n, s in intent.columns.items()}
    expected = [ex.expect for ex in intent.examples]
    found: List[Solution] = []
    tries = 0

    for main, joins in _rows_from(intent, sources, relations or []):
        known = dict(sources[main])
        for j in joins:
            known.update({c: sources[j["with"]][c] for c in j["columns"]})
        derived = _grain_choices(intent, known, text)
        if not all(derived):
            continue
        rest = [c for c in intent.columns if c not in intent.grain]
        as_rows = all(c in known for c in rest)
        for flt, uniq, der in itertools.product(
            _filter_choices(text, known), _unique_choices(text, sources[main], intent.grain),
            itertools.product(*derived),
        ):  # fmt: skip
            tries += 1
            if tries > MAX_TRIES:
                break
            base = Recipe(main=main, joins=joins, filters=flt.value, unique=uniq.value[0],
                          keep=uniq.value[1], derive={g: c.value for g, c in der})  # fmt: skip
            score = flt.score + uniq.score + sum(c.score for _, c in der)
            score += 0.6 if len(intent.inputs) > 1 and not joins else 0.0
            # A first row of many: the table each row of the others points at comes second.
            score += 0.5 if len(intent.inputs) == 1 or len(sources[main]) >= max(map(len, sources.values())) else 0.0  # fmt: skip
            if as_rows:
                found += _as_rows(base, score, intent, frames, expected, tolerances)
            if rest:
                found += _added_up(
                    base, score, intent, rest, known, text, frames, expected, tolerances
                )
    # A number the person said and the recipe ignores is a rule left out, whatever the
    # examples say: someone has to read the request, so it is not solved here.
    found = [s for s in found if not _unread(request, s.recipe)]
    if not found:
        return None
    found.sort(key=lambda s: -s.score)
    best = found[0]
    best.assumptions = _assumptions(best.recipe, found, text) + [
        f"{c} is {best.recipe.measures[c]}; the examples fit {other} as well."
        for c, other in best.open.items()
    ]
    return best


def corrected(
    intent: Any, request: str = "", relations: Optional[List[Dict[str, Any]]] = None
) -> Tuple[Dict[str, List[Dict[str, Any]]], List[str]]:
    """``({example: its right rows}, what changed)`` for a drafted *intent* whose examples do
    not follow from their own rows. Two mistakes a model makes, and only those:

    * a row of zeros for a group none of whose rows count ("only paid orders", and a
      customer with none): a group with no row is not in the result;
    * a sum done wrong: the words ask for one aggregate with no doubt (:func:`by_words`), it
      gives exactly the groups expected, and most of the figures.

    Anything else may be a rule the recipe does not know, and is left as it was written."""
    if not supported(intent) or solve(intent, request, relations):
        return {}, []
    trimmed, fixes, notes = _without_empty_groups(intent)
    if fixes and solve(trimmed, request, relations):
        return fixes, notes
    for start, fixed, said in ((trimmed, fixes, notes), (intent, {}, [])):
        recipe = by_words(start, request, relations)
        if recipe is None:
            continue
        sums: Dict[str, List[Dict[str, Any]]] = {}
        changes: List[str] = []
        figures = 0
        for ex in start.examples:
            rows = _example_rows(start, recipe, ex)
            changed = None if rows is None else _figures_changed(start, ex, rows)
            if rows is None or changed is None:
                break
            figures += sum(len([c for c in row if c not in intent.grain]) for row in ex.expect)
            if changed:
                sums[ex.name] = _with_figures(start, ex, rows)
                changes += [f"Example '{ex.name}': {c}" for c in changed]
        else:
            # Most figures were right already: the rule is this one, and the rest are slips.
            if sums and 2 * len(changes) <= figures:
                return {**fixed, **sums}, said + changes
    return {}, []


def by_words(
    intent: Any, request: str = "", relations: Optional[List[Dict[str, Any]]] = None
) -> Optional[Recipe]:
    """The recipe the words alone ask for, when each aggregate is named without doubt (the
    total of one column, a count). Among the ways to say the grain, the one that gives most
    of the groups the examples expect."""
    if not supported(intent):
        return None
    text = " ".join(f"{request} . {intent.want}".lower().split())
    # An input no example gives a row of takes no part in them.
    sources = {p: c for p in intent.inputs if (c := _columns(intent, p))}
    if not sources:
        return None
    rest = [c for c in intent.columns if c not in intent.grain]
    best: Optional[Tuple[float, Recipe]] = None
    for main, joins in _rows_from(intent, sources, relations or []):
        known = dict(sources[main])
        for j in joins:
            known.update({c: sources[j["with"]][c] for c in j["columns"]})
        measures = {c: _named_measure(c, text, known, intent, main) for c in rest}
        derived = _grain_choices(intent, known, text)
        if not rest or None in measures.values() or not all(derived):
            continue
        conditions = max(_filter_choices(text, known), key=lambda c: c.score).value
        unique, keep = max(
            _unique_choices(text, sources[main], intent.grain), key=lambda c: c.score
        ).value
        tops = _top_choices(text, rest)
        for der in itertools.product(*derived):
            recipe = Recipe(main=main, joins=joins, filters=conditions, unique=unique, keep=keep,
                            derive={g: c.value for g, c in der},
                            measures={c: str(m) for c, m in measures.items()},
                            top=tops[0] if tops else {})  # fmt: skip
            if _unread(request, recipe):
                continue
            hits = 0
            for ex in intent.examples:
                made = {_group(intent, r) for r in _example_rows(intent, recipe, ex) or []}
                hits += len(made & {_group(intent, r) for r in ex.expect})
            score = hits - 0.1 * len(joins)
            if hits and (best is None or score > best[0]):
                best = (score, recipe)
    return best[1] if best else None


def _named_measure(
    name: str, text: str, known: Dict[str, _Column], intent: Any, main: str
) -> Optional[str]:
    """The one aggregate *name* asks for, or ``None`` when another could be meant."""
    first, *others = _measure_choices(name, text, known, intent.grain) or [_Choice(None)]
    same = {"count(*)"} | {f"count(distinct {c})" for c in known if _identifies(intent, main, c)}
    others = [o for o in others if not {first.value, o.value} <= same]
    clear = first.score >= 2.0 and (not others or first.score - others[0].score >= 0.9)
    return str(first.value) if clear else None


def _without_empty_groups(
    intent: Any,
) -> Tuple[Any, Dict[str, List[Dict[str, Any]]], List[str]]:
    """*intent* without the expected rows whose every figure is zero or empty."""
    fixes: Dict[str, List[Dict[str, Any]]] = {}
    notes: List[str] = []
    examples = []
    for ex in intent.examples:
        kept = []
        for row in ex.expect:
            figures = [v for c, v in row.items() if c not in intent.grain]
            if figures and all(v in (0, None) for v in figures):
                group = ", ".join(str(row.get(g)) for g in intent.grain)
                notes.append(
                    f"Example '{ex.name}': no row counts for {group}, so it is not in the result"
                )
            else:
                kept.append(row)
        if len(kept) < len(ex.expect):
            fixes[ex.name] = kept
        examples.append(replace(ex, expect=kept))
    return replace(intent, examples=examples), fixes, notes


def _example_rows(intent: Any, recipe: Recipe, example: Any) -> Optional[List[Dict[str, Any]]]:
    one = replace(intent, examples=[example])
    columns = {p: list(_columns(intent, p)) for p in intent.inputs}
    return _run(steps_of(recipe, intent), _frames(one, columns)[0], recipe.main)


def _with_figures(intent: Any, example: Any, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The rows *example* expects, as written, with the wrong figures replaced."""
    right = {_group(intent, r): r for r in rows}
    out = []
    for row in example.expect:
        made = right[_group(intent, row)]
        out.append({c: v if c in intent.grain or _close(v, made[c], intent.columns[c].tolerance)
                    else made[c] for c, v in row.items()})  # fmt: skip
    return out


def _figures_changed(intent: Any, example: Any, rows: List[Dict[str, Any]]) -> Optional[List[str]]:
    """The figures of *example* that differ from *rows*; ``None`` when their groups do."""
    made = {_group(intent, r): r for r in rows}
    if len(made) != len(example.expect) or {_group(intent, r) for r in example.expect} != set(made):
        return None
    changes: List[str] = []
    for row in example.expect:
        right = made[_group(intent, row)]
        for c, v in row.items():
            if c not in intent.grain and not _close(v, right[c], intent.columns[c].tolerance):
                group = ", ".join(str(row[g]) for g in intent.grain)
                changes.append(f"{c} of {group} is {right[c]}, not {v}")
    return changes


def _identifies(intent: Any, param: str, column: str) -> bool:
    """Whether *column* says which row of *param* it is: equal only in repeated rows."""
    for ex in intent.examples:
        seen: Dict[str, Any] = {}
        for row in intent.rows_given(ex, param):
            if column not in row or seen.setdefault(str(row[column]), row) != row:
                return False
    return _Column(column, []).identity


def _group(intent: Any, row: Dict[str, Any]) -> Tuple[str, ...]:
    from ducta_server.intent.verify import day_of, normalize

    return tuple(str(day_of(normalize(row.get(g)))) for g in intent.grain)


def _close(a: Any, b: Any, tolerance: Optional[float]) -> bool:
    if _is_number(a) and _is_number(b):
        return abs(float(a) - float(b)) <= (tolerance or 1e-9)
    return str(a) == str(b)


def _unread(request: str, recipe: Recipe) -> List[str]:
    """The numbers of *request* that no rule of *recipe* uses."""
    said = re.findall(r"(?<![\w.-])\d+(?:\.\d+)?(?![\w-])", request)
    used = " ".join([*recipe.filters, *recipe.measures.values(), str(recipe.top.get("n", ""))])
    return [n for n in said if not re.search(rf"(?<![\d.]){re.escape(n)}(?![\d.])", used)]


def _as_rows(base: Recipe, score: float, intent: Any, frames: List[Dict[str, Any]],
             expected: List[Any], tolerances: Dict[str, Optional[float]]) -> List[Solution]:  # fmt: skip
    steps = steps_of(base, intent)
    same = {c: c for c in intent.columns}
    for f, want in zip(frames, expected, strict=True):
        rows = _run(steps, f, base.main)
        if rows is None or not _fits(want, rows, same, tolerances):
            return []
    return [Solution(base, score + 1.0)]


def _added_up(base: Recipe, score: float, intent: Any, rest: List[str], known: Dict[str, _Column],
              text: str, frames: List[Dict[str, Any]], expected: List[Any],
              tolerances: Dict[str, Optional[float]]) -> List[Solution]:  # fmt: skip
    """Every aggregate computed once, then each result column matched on its own."""
    choices = {c: _measure_choices(c, text, known, intent.grain) for c in rest}
    formulas = list(dict.fromkeys(x.value for cs in choices.values() for x in cs))
    alias = {f: f"m{i}" for i, f in enumerate(formulas)}
    steps = prepare_steps(base) + [
        {"aggregate": {"by": list(intent.grain), "measures": {a: f for f, a in alias.items()}}}
    ]
    results = [_run(steps, f, base.main) for f in frames]
    if any(r is None for r in results):
        return []
    grain = {g: g for g in intent.grain}
    same_count = {"count(*)"} | {
        f"count(distinct {c})" for c in known if _identifies(intent, base.main, c)
    }
    tops = _top_choices(text, rest)
    out: List[Solution] = []
    for top in [{}, *tops] if tops else [{}]:
        picked: Dict[str, _Choice] = {}
        doubts: Dict[str, str] = {}
        for c in rest:
            for choice in choices[c]:
                names = {**grain, c: alias[choice.value]}
                if all(
                    _fits(want, _cut(rows or [], top, choice, alias, c), names, tolerances)
                    for rows, want in zip(results, expected, strict=True)
                ):
                    if c not in picked:
                        picked[c] = choice
                        continue
                    if picked[c].score - choice.score >= 1.0:
                        break
                    if {picked[c].value, choice.value} <= same_count:
                        continue  # two ways to count the same rows
                    doubts[c] = choice.value
                    break
        if len(picked) < len(rest):
            continue
        recipe = replace(base, measures={c: x.value for c, x in picked.items()}, top=top)
        # A limit the words ask for and the examples never reach is still asked for.
        worth = (
            score
            + sum(x.score for x in picked.values())
            + (3.0 if top else (-3.0 if tops else 0.0))
        )
        # The parts were matched one by one: the whole must give the rows too.
        whole = steps_of(recipe, intent)
        same = {c: c for c in intent.columns}
        if all(
            (rows := _run(whole, f, base.main)) is not None and _fits(want, rows, same, tolerances)
            for f, want in zip(frames, expected, strict=True)
        ):
            out.append(Solution(recipe, worth, open=doubts))
    return out


def _cut(rows: List[Dict[str, Any]], top: Dict[str, Any], choice: _Choice, alias: Dict[str, str],
         column: str) -> List[Dict[str, Any]]:  # fmt: skip
    """The first rows by *top*, when it orders by the column being matched."""
    if not top:
        return rows
    by, way = top["order_by"][0].rsplit(" ", 1)
    if by != column:
        return rows if len(rows) <= top["n"] else []
    key = alias[choice.value]
    if not all(_is_number(r.get(key)) for r in rows):
        return []
    return sorted(rows, key=lambda r: r[key], reverse=way == "desc")[: top["n"]]


def _assumptions(best: Recipe, found: List[Solution], text: str) -> List[str]:
    """What the examples leave open: another choice gives their rows as well."""
    out: List[str] = []
    others = [s.recipe for s in found[1:]]
    if any(bool(o.unique) != bool(best.unique) for o in others):
        out.append(
            "Repeated rows count once; no example has a repeated row."
            if best.unique
            else "Repeated rows all count; no example has a repeated row."
        )
    if best.filters and any(not o.filters for o in others):
        out.append(
            f"Only rows where {' and '.join(best.filters)} count; no example leaves one out."
        )
    if best.top and any(not o.top for o in others):
        out.append(f"Only the first {best.top['n']} rows are kept; no example has more.")
    how = [str(j.get("how", "left")) for j in best.joins]
    if "left" in how:
        out.append("A row with no match in the joined dataset is kept, with empty columns.")
    return out
