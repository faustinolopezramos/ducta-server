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


The semantic model: what each kind of definition holds, and how it is checked.

A definition is **data, never code** (ADR 0003 §2). A metric is an aggregation of a
column with filters from a closed list of operators, or an arithmetic expression over
other metrics written ``[Net sales] / [Orders]``; the expression is parsed by the small
grammar below and never evaluated or turned into SQL here. Computing a value is the
read-only query engine's job (ADR 0002), which compiles this structure.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Literal, Mapping, Optional, Set, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ducta_server.understand.discovery import ROLES

KINDS = ("column", "entity", "dimension", "metric", "kpi", "rule", "synonym", "context")
CLASSIFICATIONS = ("public", "internal", "sensitive", "pii")
AGGREGATIONS = ("sum", "count", "count_distinct", "avg", "min", "max")
OPERATORS = ("=", "!=", "<", "<=", ">", ">=", "in", "not_in", "is_null", "not_null")
#: Aggregations that only make sense on numbers.
NUMERIC_AGGREGATIONS = ("sum", "avg")

Scalar = Union[str, int, float, bool]
_TEXT = Field(default="", max_length=4000)


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    description: str = _TEXT


class ColumnBody(_Body):
    """A data dictionary entry."""

    dataset: str = Field(min_length=1, max_length=300)
    column: str = Field(min_length=1, max_length=300)
    classification: Optional[Literal["public", "internal", "sensitive", "pii"]] = None
    role: Optional[Literal["identifier", "date", "category", "metric", "text", "boolean"]] = None
    rules: List[str] = Field(default_factory=list, max_length=20)


class EntityBody(_Body):
    dataset: str = Field(min_length=1, max_length=300)
    key: List[str] = Field(min_length=1, max_length=5)


class DimensionBody(_Body):
    """A column to slice by, or a hierarchy: ``levels`` from the widest to the finest."""

    dataset: str = Field(min_length=1, max_length=300)
    column: Optional[str] = Field(default=None, max_length=300)
    levels: List[str] = Field(default_factory=list, max_length=10)
    entity: Optional[str] = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _one_shape(self) -> "DimensionBody":
        if bool(self.column) == bool(self.levels):
            raise ValueError("give either a column, or levels (a hierarchy of 2 or more columns)")
        if self.levels and len(self.levels) < 2:
            raise ValueError("a hierarchy needs at least 2 levels")
        return self


class Filter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column: str = Field(min_length=1, max_length=300)
    op: Literal["=", "!=", "<", "<=", ">", ">=", "in", "not_in", "is_null", "not_null"]
    value: Optional[Union[Scalar, List[Scalar]]] = None

    @model_validator(mode="after")
    def _value_fits(self) -> "Filter":
        if self.op in ("is_null", "not_null"):
            if self.value is not None:
                raise ValueError(f"'{self.op}' takes no value")
        elif self.op in ("in", "not_in"):
            if not isinstance(self.value, list) or not self.value or len(self.value) > 100:
                raise ValueError(f"'{self.op}' takes a list of 1 to 100 values")
        elif self.value is None or isinstance(self.value, list):
            raise ValueError(f"'{self.op}' takes one value")
        return self


class MetricBody(_Body):
    """``aggregation`` of ``dataset.column`` where ``filters`` hold, or ``expression``."""

    unit: Optional[str] = Field(default=None, max_length=40)
    aggregation: Optional[Literal["sum", "count", "count_distinct", "avg", "min", "max"]] = None
    dataset: Optional[str] = Field(default=None, max_length=300)
    column: Optional[str] = Field(default=None, max_length=300)
    filters: List[Filter] = Field(default_factory=list, max_length=20)
    expression: Optional[str] = Field(default=None, max_length=1000)
    synonyms: List[str] = Field(default_factory=list, max_length=20)
    #: The date that places each row in time ("this month" filters on it); a derived
    #: metric takes the dates of the metrics it uses.
    time_column: Optional[str] = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _one_shape(self) -> "MetricBody":
        if self.expression:
            if self.aggregation or self.dataset or self.column or self.filters or self.time_column:
                raise ValueError("a derived metric has an expression and nothing else to compute")
            references(self.expression)  # raises on a malformed expression
            return self
        if not self.aggregation or not self.dataset:
            raise ValueError("give an aggregation and a dataset, or an expression over metrics")
        if self.aggregation != "count" and not self.column:
            raise ValueError(f"'{self.aggregation}' needs a column")
        return self


class KpiBody(_Body):
    metric: str = Field(min_length=1, max_length=200)
    target: float
    direction: Literal["up", "down"] = "up"
    period: Literal["day", "week", "month", "quarter", "year"] = "month"


class RuleBody(_Body):
    """A business rule in words, and optionally the Ducta quality check that enforces it."""

    description: str = Field(min_length=1, max_length=4000)
    dataset: Optional[str] = Field(default=None, max_length=300)
    check: Optional[Dict[str, Dict[str, Any]]] = None

    @model_validator(mode="after")
    def _check_shape(self) -> "RuleBody":
        if self.check is not None:
            if len(self.check) != 1:
                raise ValueError("check names exactly one Ducta check: {range: {column: …}}")
            if not self.dataset:
                raise ValueError("a rule with a check names its dataset")
        return self


class SynonymBody(_Body):
    targets: List[str] = Field(min_length=1, max_length=20)


class ContextBody(_Body):
    description: str = Field(min_length=1, max_length=8000)
    entity: Optional[str] = Field(default=None, max_length=200)


BODIES: Dict[str, type[_Body]] = {
    "column": ColumnBody,
    "entity": EntityBody,
    "dimension": DimensionBody,
    "metric": MetricBody,
    "kpi": KpiBody,
    "rule": RuleBody,
    "synonym": SynonymBody,
    "context": ContextBody,
}


class InvalidBody(ValueError):
    def __init__(self, problems: List[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def parse_body(kind: str, body: Mapping[str, Any]) -> Dict[str, Any]:
    """*body* validated for *kind* and normalised (unknown keys refused)."""
    model = BODIES.get(kind)
    if model is None:
        raise InvalidBody([f"unknown kind '{kind}' (one of {', '.join(KINDS)})"])
    try:
        return model.model_validate(dict(body)).model_dump(exclude_none=True)
    except ValidationError as e:
        raise InvalidBody([_problem(err) for err in e.errors()]) from e


def _problem(err: Mapping[str, Any]) -> str:
    where = ".".join(str(p) for p in err.get("loc", ()))
    message = str(err.get("msg", "invalid")).removeprefix("Value error, ")
    return f"{where}: {message}" if where else message


# ── derived metric expressions ───────────────────────────────────────────────

_TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|\[([^\[\]]{1,200})\]|([-+*/()]))")


def _tokenize(text: str) -> List[tuple[str, str]]:
    tokens, pos = [], 0
    text = text.rstrip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m:
            raise InvalidBody(
                [f"expression: '{text[pos : pos + 20]}' is not a number, a [metric] or + - * / ( )"]
            )
        number, name, op = m.groups()
        tokens.append(("num", number) if number else ("name", name.strip()) if name else ("op", op))
        pos = m.end()
    return tokens


#: A parsed expression: ``("num", 2.0)``, ``("metric", "Net sales")``, ``("neg", node)``
#: or ``(op, left, right)`` with ``op`` one of ``+ - * /``.
Expression = tuple


def parse_expression(expression: str) -> Expression:
    """The tree of *expression*; raises :class:`InvalidBody` when malformed.

    Grammar: ``expr := term (("+"|"-") term)*``, ``term := factor (("*"|"/") factor)*``,
    ``factor := number | "[" name "]" | "(" expr ")" | "-" factor``.
    """
    tokens = _tokenize(expression)
    pos = 0

    def peek() -> Optional[tuple[str, str]]:
        return tokens[pos] if pos < len(tokens) else None

    def take() -> tuple[str, str]:
        nonlocal pos
        token = peek()
        if token is None:
            raise InvalidBody(["expression: it ends too early"])
        pos += 1
        return token

    def factor() -> Expression:
        kind, value = take()
        if kind == "num":
            return ("num", float(value))
        if kind == "name":
            return ("metric", value)
        if value == "-":
            return ("neg", factor())
        if value == "(":
            inner = expr()
            if take() != ("op", ")"):
                raise InvalidBody(["expression: a '(' is not closed"])
            return inner
        raise InvalidBody([f"expression: '{value}' cannot start a term"])

    def term() -> Expression:
        node = factor()
        while peek() in (("op", "*"), ("op", "/")):
            node = (take()[1], node, factor())
        return node

    def expr() -> Expression:
        node = term()
        while peek() in (("op", "+"), ("op", "-")):
            node = (take()[1], node, term())
        return node

    tree = expr()
    if peek() is not None:
        raise InvalidBody([f"expression: unexpected '{peek()[1]}'"])  # type: ignore[index]
    if not _names(tree):
        raise InvalidBody(["expression: it uses no metric; write metric names as [Name]"])
    return tree


def _names(node: Expression) -> Set[str]:
    if node[0] == "metric":
        return {node[1]}
    if node[0] == "num":
        return set()
    return set().union(*(_names(child) for child in node[1:]))


def references(expression: str) -> Set[str]:
    """The metric names *expression* uses; raises :class:`InvalidBody` when malformed."""
    return _names(parse_expression(expression))


# ── checks against the data and the other definitions ───────────────────────


def problems(
    kind: str,
    body: Mapping[str, Any],
    columns: Mapping[str, Mapping[str, str]],
    metrics: Mapping[str, Mapping[str, Any]],
    name: str = "",
) -> List[str]:
    """What *body* names that does not exist or does not fit.

    *columns* is ``{dataset: {column: kind}}`` from the latest profiles; *metrics* is
    ``{name: body}`` of the project's other metrics (any revision).
    """
    found: List[str] = []

    def column(dataset: Optional[str], col: Optional[str], label: str) -> Optional[str]:
        if not dataset:
            return None
        if dataset not in columns:
            found.append(
                f"{label}: '{dataset}' is not profiled yet; profile it so its columns are known"
            )
            return None
        if col is None:
            return None
        if col not in columns[dataset]:
            found.append(f"{label}: '{dataset}' has no column '{col}'")
            return None
        return columns[dataset][col]

    dataset = body.get("dataset")
    if kind == "column":
        column(dataset, body.get("column"), "column")
    elif kind == "entity":
        for key in body.get("key", []):
            column(dataset, key, "key")
    elif kind == "dimension":
        for col in [body["column"]] if body.get("column") else body.get("levels", []):
            column(dataset, col, "dimension")
    elif kind == "metric":
        if body.get("expression"):
            used = references(body["expression"])
            missing = sorted(used - set(metrics))
            if missing:
                found.append(f"expression: no metric named {', '.join(missing)}")
            elif name and _cycles(name, used, metrics):
                found.append("expression: it refers back to itself through other metrics")
        else:
            col_kind = column(dataset, body.get("column"), "column")
            if body.get("aggregation") in NUMERIC_AGGREGATIONS and col_kind not in (
                None,
                "numeric",
            ):
                found.append(
                    f"{body['aggregation']} needs a numeric column; '{body.get('column')}' is {col_kind}"
                )
            for f in body.get("filters", []):
                column(dataset, f.get("column"), "filter")
            time_kind = column(dataset, body.get("time_column"), "time_column")
            if time_kind in ("numeric", "boolean"):
                found.append(
                    f"time_column: '{body.get('time_column')}' holds {time_kind}, not dates"
                )
    elif kind == "kpi":
        if body.get("metric") not in metrics:
            found.append(f"metric: no metric named '{body.get('metric')}'")
    elif kind == "rule" and body.get("check"):
        column(dataset, None, "rule")
        found.extend(check_problems(body["check"], columns.get(dataset or "", {})))
    return found


def _cycles(name: str, used: Iterable[str], metrics: Mapping[str, Mapping[str, Any]]) -> bool:
    seen: Set[str] = set()
    stack = list(used)
    while stack:
        current = stack.pop()
        if current == name:
            return True
        if current in seen:
            continue
        seen.add(current)
        expression = (metrics.get(current) or {}).get("expression")
        if expression:
            stack.extend(references(expression))
    return False


def check_problems(check: Mapping[str, Mapping[str, Any]], cols: Mapping[str, str]) -> List[str]:
    """A Ducta check named and parametrised as the engine knows it (types are checked when
    the rule is written to the project, by Ducta's own validation)."""
    from ducta_server.engine.edit import COMMON_CHECK_PARAMS, QUALITY_CHECKS_REGISTRY

    found: List[str] = []
    ((name, params),) = check.items()
    check_class = QUALITY_CHECKS_REGISTRY.get(name)
    if check_class is None:
        return [
            f"check: '{name}' is not a Ducta check ({', '.join(sorted(QUALITY_CHECKS_REGISTRY))})"
        ]
    declared = getattr(check_class, "CONFIG_PARAMS", None)
    if declared is not None:
        for key in params:
            if key not in declared and key not in COMMON_CHECK_PARAMS:
                found.append(f"check: '{name}' has no parameter '{key}'")
    for key in ("column",):
        if isinstance(params.get(key), str) and cols and params[key] not in cols:
            found.append(f"check: no column '{params[key]}'")
    for col in params.get("columns") or []:
        if cols and col not in cols:
            found.append(f"check: no column '{col}'")
    return found


def synonym_terms(objects: Iterable[Mapping[str, Any]]) -> Dict[str, Set[str]]:
    """``{term: {metric names}}`` from synonym definitions and metrics' own synonyms.

    Terms compare without case or surrounding spaces; a metric's own name counts as a
    term too, so "ventas" naming a metric and a synonym of another is ambiguous.
    """
    metrics = {o["name"] for o in objects if o["kind"] == "metric"}
    terms: Dict[str, Set[str]] = {}

    def add(term: str, metric: str) -> None:
        terms.setdefault(term.strip().lower(), set()).add(metric)

    for o in objects:
        body = o.get("body") or {}
        if o["kind"] == "metric":
            add(o["name"], o["name"])
            for s in body.get("synonyms", []):
                add(s, o["name"])
        elif o["kind"] == "synonym":
            for target in body.get("targets", []):
                if target in metrics:
                    add(o["name"], target)
    return terms


def approved_pii(objects: Iterable[Mapping[str, Any]]) -> Dict[str, Set[str]]:
    """``{dataset: lower-cased columns}`` an approved, active definition classifies as
    ``pii``. They are personal data from the moment they are approved, before the export
    writes them to the catalog's ``metadata.pii``."""
    found: Dict[str, Set[str]] = {}
    for o in objects:
        if o.get("kind") != "column" or o.get("state") != "active" or not o.get("approved"):
            continue
        body = o["approved"].get("body") or {}
        if body.get("classification") == "pii" and body.get("dataset") and body.get("column"):
            found.setdefault(str(body["dataset"]), set()).add(str(body["column"]).lower())
    return found


def ambiguous(objects: Iterable[Mapping[str, Any]]) -> Dict[str, List[str]]:
    """Terms that may mean two or more metrics: shown to people, never resolved here."""
    return {
        term: sorted(names)
        for term, names in sorted(synonym_terms(list(objects)).items())
        if len(names) > 1
    }


__all__ = ["KINDS", "ROLES", "parse_body", "problems", "references", "ambiguous", "InvalidBody"]
