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

A plan's names, resolved against the vocabulary: which approved metrics, which
columns, which tables joined through which **confirmed** relationships, and which
days. Anything that does not resolve stops here with the reason and close names;
nothing is guessed.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional, Set, Tuple

from ducta_server.analyst import periods
from ducta_server.analyst.errors import Forbidden, Unsupported
from ducta_server.analyst.plan import AnalyticPlan
from ducta_server.analyst.vocabulary import Metric, Vocabulary, _close
from ducta_server.understand import semantic

#: Joins one question may need; more is refused as too costly to explain and run.
MAX_JOINS = 3
BASE_ALIAS = "b"


@dataclass
class Ref:
    """One column of the query: ``alias.column`` of ``dataset``, shown as ``label``."""

    dataset: str
    column: str
    alias: str
    label: str
    kind: str = ""


@dataclass
class Join:
    dataset: str
    alias: str
    parent_alias: str
    #: ``(column of the parent side, column of this dataset)``
    pairs: List[Tuple[str, str]]


@dataclass
class Resolved:
    plan: AnalyticPlan
    metrics: List[Metric]
    #: Every simple metric the answer computes, by name (the requested ones and those
    #: derived metrics use).
    simple: Dict[str, Metric]
    #: Derived metrics used, by name (the requested ones and those nested in them).
    derived: Dict[str, Metric]
    dataset: str
    #: Datasets in query order: ``t0`` is the base, then one per join.
    datasets: List[str]
    joins: List[Join]
    dimensions: List[Ref]
    filters: List[Tuple[Ref, Dict[str, Any]]]
    time: Optional[Ref]
    window: Optional[periods.Window]
    previous: Optional[periods.Window]
    warnings: List[str] = field(default_factory=list)

    def alias_of(self, dataset: str) -> str:
        if dataset == self.dataset:
            return BASE_ALIAS
        return next(j.alias for j in self.joins if j.dataset == dataset)


def _columns(text: str) -> List[str]:
    return [c.strip() for c in text.split(",") if c.strip()]


def _edges(vocab: Vocabulary) -> Dict[str, List[Tuple[str, List[Tuple[str, str]]]]]:
    """``{dataset: [(dataset it can join, [(its column, the other's column)])]}``.

    A row joins at most one row on the other side (many-to-one, or one-to-one either
    way), so joining never repeats a row and never inflates a sum.
    """
    edges: Dict[str, List[Tuple[str, List[Tuple[str, str]]]]] = {}
    for r in vocab.relationships:
        pairs = list(zip(_columns(r["from_column"]), _columns(r["to_column"]), strict=False))
        if not pairs:
            continue
        edges.setdefault(r["from_dataset"], []).append((r["to_dataset"], pairs))
        if r.get("cardinality") == "one_to_one":
            edges.setdefault(r["to_dataset"], []).append(
                (r["from_dataset"], [(b, a) for a, b in pairs])
            )
    return edges


def _paths(vocab: Vocabulary, base: str) -> Dict[str, List[Tuple[str, str, List[Tuple[str, str]]]]]:
    """``{dataset: [(from, to, pairs), …]}``: the shortest confirmed path from *base*."""
    edges = _edges(vocab)
    paths: Dict[str, List[Tuple[str, str, List[Tuple[str, str]]]]] = {base: []}
    queue = deque([base])
    while queue:
        here = queue.popleft()
        if len(paths[here]) >= MAX_JOINS:
            continue
        for there, pairs in edges.get(here, []):
            if there not in paths:
                paths[there] = paths[here] + [(here, there, pairs)]
                queue.append(there)
    return paths


class _Builder:
    def __init__(self, vocab: Vocabulary, base: str, can_read_pii: bool) -> None:
        self.vocab = vocab
        self.base = base
        self.can_read_pii = can_read_pii
        self.paths = _paths(vocab, base)
        self.joins: List[Join] = []

    def alias(self, dataset: str) -> str:
        if dataset == self.base:
            return BASE_ALIAS
        path = self.paths.get(dataset)
        if path is None:
            raise Unsupported(
                f"Nothing links {self.base} to {dataset}: confirm the relationship between "
                "them in Understand › Relationships."
            )
        parent = BASE_ALIAS
        for _, there, pairs in path:
            existing = next((j for j in self.joins if j.dataset == there), None)
            if existing is None:
                existing = Join(there, f"j{len(self.joins) + 1}", parent, pairs)
                self.joins.append(existing)
            parent = existing.alias
        if len(self.joins) > MAX_JOINS:
            raise Unsupported(f"The question needs more than {MAX_JOINS} tables joined.")
        return parent

    def ref(self, dataset: str, column: str, label: str, use: str) -> Ref:
        if self.vocab.is_pii(dataset, column) and not self.can_read_pii:
            raise Forbidden(
                f"{dataset}.{column} holds personal data; you may not {use} it "
                "(it takes the data.read.pii permission)."
            )
        kind = self.vocab.columns.get(dataset, {}).get(column, "")
        return Ref(dataset, column, self.alias(dataset), label, kind)

    def field(self, name: str, use: str) -> List[Ref]:
        """The columns *name* means: a dimension, ``dataset.column``, or a column name."""
        vocab = self.vocab
        dims = {d.lower(): d for d in vocab.dimensions}
        if name.lower() in dims:
            dim = vocab.dimensions[dims[name.lower()]]
            many = len(dim.columns) > 1
            return [self.ref(dim.dataset, c, c if many else dim.name, use) for c in dim.columns]
        if "." in name:
            dataset, column = name.rsplit(".", 1)
            if column in vocab.columns.get(dataset, {}):
                return [self.ref(dataset, column, column, use)]
        reachable = [self.base] + [d for d in self.paths if d != self.base]
        found = [d for d in reachable if name in vocab.columns.get(d, {})]
        if self.base in found:
            return [self.ref(self.base, name, name, use)]
        if len(found) > 1:
            # The same column name in two linked tables: say which, never pick one.
            raise Unsupported(
                f"'{name}' is a column of {', '.join(found)}; name the table.",
                [f"{d}.{name}" for d in found],
            )
        if found:
            return [self.ref(found[0], name, name, use)]
        options = list(vocab.dimensions) + [
            f"{d}.{c}" for d in reachable for c in vocab.columns.get(d, {})
        ]
        raise Unsupported(
            f"There is no dimension or column called '{name}' reachable from {self.base}.",
            _close(name, options),
        )


def _split_metrics(
    vocab: Vocabulary, metrics: List[Metric]
) -> Tuple[Dict[str, Metric], Dict[str, Metric]]:
    """``(simple, derived)``: every metric the answer computes, through derived ones."""
    found: Dict[str, Metric] = {}
    derived: Dict[str, Metric] = {}
    stack = list(metrics)
    seen: Set[str] = set()
    while stack:
        m = stack.pop()
        if m.name in seen:
            continue
        seen.add(m.name)
        if m.body.get("expression"):
            derived[m.name] = m
            for used in semantic.references(m.body["expression"]):
                if used not in vocab.metrics:
                    raise Unsupported(
                        f"'{m.name}' uses '{used}', which is not an approved metric yet."
                    )
                stack.append(vocab.metrics[used])
        else:
            found[m.name] = m
    return found, derived


def _unique_labels(refs: List[Ref], taken: Set[str]) -> List[Ref]:
    """*refs* with distinct output names: a repeated one (``nombre`` of two tables, or a
    dimension named like a metric) gets its table's name, ``nombre (clientes)``."""
    seen = set(taken)
    out: List[Ref] = []
    for ref in refs:
        if any(ref.dataset == o.dataset and ref.column == o.column for o in out):
            continue  # the same column twice is one group
        label = ref.label
        if label.lower() in seen:
            label = f"{ref.label} ({ref.dataset.rsplit('.', 1)[-1]})"
        seen.add(label.lower())
        out.append(Ref(ref.dataset, ref.column, ref.alias, label, ref.kind))
    return out


def resolve(
    plan: AnalyticPlan, vocab: Vocabulary, *, today: date, can_read_pii: bool = False
) -> Resolved:
    metrics: List[Metric] = []
    for name in plan.metrics:  # a name and its synonym are one metric, asked once
        m = vocab.metric(name)
        if all(m.name != other.name for other in metrics):
            metrics.append(m)
    simple, derived = _split_metrics(vocab, metrics)
    datasets = {m.body["dataset"] for m in simple.values()}
    if len(datasets) > 1:
        raise Unsupported(
            "These metrics come from different tables ("
            + ", ".join(sorted(datasets))
            + "); ask about them one at a time."
        )
    base = next(iter(datasets))
    if base not in vocab.columns:
        raise Unsupported(f"{base} has not been profiled; profile it in Understand › Data.")
    for m in simple.values():
        for col in [m.body.get("column"), m.body.get("time_column")]:
            if col and col not in vocab.columns[base]:
                raise Unsupported(f"'{m.name}' uses {base}.{col}, which the data no longer has.")
    builder = _Builder(vocab, base, can_read_pii)

    time: Optional[Ref] = None
    if plan.period or plan.grain:
        columns = {m.body.get("time_column") for m in simple.values()}
        missing = sorted(m.name for m in simple.values() if not m.body.get("time_column"))
        if missing:
            raise Unsupported(
                f"'{missing[0]}' has no date defined, so it cannot be placed in time: give "
                "the metric its date column (time_column) in Understand › Model."
            )
        if len(columns) > 1:
            raise Unsupported(
                "These metrics are dated by different columns; ask about them one at a time."
            )
        column = str(next(iter(columns)))
        time = Ref(base, column, BASE_ALIAS, column, vocab.columns[base].get(column, ""))

    dimensions = _unique_labels(
        [r for name in plan.dimensions for r in builder.field(name, "group by")],
        {m.name.lower() for m in metrics} | ({plan.grain.lower()} if plan.grain else set()),
    )
    filters: List[Tuple[Ref, Dict[str, Any]]] = []
    for f in plan.filters:
        refs = builder.field(f.column, "filter by")
        if len(refs) != 1:
            raise Unsupported(f"'{f.column}' is a hierarchy; filter on one of its levels.")
        filters.append((refs[0], f.model_dump(exclude_none=True)))

    window = periods.resolve(plan.period, today)
    previous = periods.previous(window, plan.compare_to) if window and plan.compare_to else None
    return Resolved(
        plan=plan,
        metrics=metrics,
        simple=simple,
        derived=derived,
        dataset=base,
        datasets=[base] + [j.dataset for j in builder.joins],
        joins=builder.joins,
        dimensions=dimensions,
        filters=filters,
        time=time,
        window=window,
        previous=previous,
    )
