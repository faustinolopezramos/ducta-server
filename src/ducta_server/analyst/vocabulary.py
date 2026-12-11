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

What the analyst may name: approved, active definitions, confirmed relationships and
the columns of the latest profiles. Drafts, suggestions, rejected or stale
definitions and unconfirmed relationships are not part of it.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Set

from ducta_server.analyst.errors import Ambiguous, Unsupported
from ducta_server.understand import discovery, semantic


@dataclass
class Metric:
    name: str
    revision: int
    body: Dict[str, Any]

    @property
    def formula(self) -> str:
        """The metric's calculation, as a person reads it."""
        b = self.body
        if b.get("expression"):
            return str(b["expression"])
        target = f"{b['dataset']}.{b['column']}" if b.get("column") else f"{b['dataset']} rows"
        text = f"{b['aggregation']}({target})"
        filters = [describe_filter(f) for f in b.get("filters", [])]
        return text + (f" where {' and '.join(filters)}" if filters else "")


@dataclass
class Dimension:
    name: str
    dataset: str
    columns: List[str]
    description: str = ""


def describe_filter(f: Mapping[str, Any]) -> str:
    op, value = f["op"], f.get("value")
    if op == "is_null":
        return f"{f['column']} is empty"
    if op == "not_null":
        return f"{f['column']} is not empty"
    if op in ("in", "not_in"):
        values = ", ".join(repr(v) for v in value or [])
        return f"{f['column']} {'in' if op == 'in' else 'not in'} ({values})"
    return f"{f['column']} {op} {value!r}"


@dataclass
class Vocabulary:
    metrics: Dict[str, Metric] = field(default_factory=dict)
    dimensions: Dict[str, Dimension] = field(default_factory=dict)
    #: ``{dataset: {column: kind}}`` from the latest profiles.
    columns: Dict[str, Dict[str, str]] = field(default_factory=dict)
    #: ``{dataset: {column: role}}`` (identifier, date, category, metric, text, boolean).
    roles: Dict[str, Dict[str, str]] = field(default_factory=dict)
    #: Confirmed relationships, as the store returns them.
    relationships: List[Dict[str, Any]] = field(default_factory=list)
    #: ``{term: {metric names}}``: names and synonyms of approved metrics.
    terms: Dict[str, Set[str]] = field(default_factory=dict)
    #: ``{dataset: lower-cased columns}``: the catalog's ``metadata.pii`` and the columns an
    #: approved definition classifies as ``pii``.
    pii: Dict[str, Set[str]] = field(default_factory=dict)
    #: ``{dataset: {fingerprint, profiled_at, rows, sampled}}``.
    sources: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    #: Approved column descriptions: ``{dataset: {column: description}}``.
    descriptions: Dict[str, Dict[str, str]] = field(default_factory=dict)
    #: Approved business context notes.
    context: List[str] = field(default_factory=list)

    @property
    def ambiguous(self) -> Dict[str, List[str]]:
        return {t: sorted(n) for t, n in sorted(self.terms.items()) if len(n) > 1}

    def metric(self, name: str) -> Metric:
        """The approved metric *name* means (its name or a synonym, any case)."""
        if name in self.metrics:
            return self.metrics[name]
        names = self.terms.get(name.strip().lower(), set())
        if len(names) == 1:
            return self.metrics[next(iter(names))]
        if len(names) > 1:
            raise Ambiguous(name, sorted(names))
        raise Unsupported(
            f"There is no approved metric called '{name}'.",
            _close(name, list(self.metrics) + list(self.terms)),
        )

    def is_pii(self, dataset: str, column: str) -> bool:
        return column.lower() in self.pii.get(dataset, set())


def _close(word: str, options: Iterable[str]) -> List[str]:
    lowered: Dict[str, str] = {}
    for o in options:  # the first spelling wins: a metric's own name over a synonym key
        lowered.setdefault(o.lower(), o)
    return [lowered[m] for m in difflib.get_close_matches(word.lower(), list(lowered), n=3)]


def build(
    objects: Iterable[Mapping[str, Any]],
    relationships: Iterable[Mapping[str, Any]],
    profiles: Mapping[str, Mapping[str, Any]],
    pii: Optional[Mapping[str, Iterable[str]]] = None,
) -> Vocabulary:
    """The vocabulary of a project from what :class:`UnderstandStore` returns.

    *profiles* is ``{dataset: stored profile}`` (``latest_profiles``); *pii* is
    ``{dataset: columns}`` from the catalog's ``metadata.pii``.
    """
    vocab = Vocabulary()
    for dataset, stored in profiles.items():
        profile = stored.get("profile") or {}
        vocab.columns[dataset] = {c["name"]: c.get("kind", "") for c in profile.get("columns", [])}
        vocab.roles[dataset] = {c: r["role"] for c, r in discovery.roles_of(profile).items()}
        vocab.sources[dataset] = {
            "fingerprint": stored.get("fingerprint"),
            "profiled_at": stored.get("created_at"),
            "rows": profile.get("row_count"),
            "sampled": bool(stored.get("sampled")),
        }
    for dataset, columns in (pii or {}).items():
        vocab.pii[dataset] = {str(c).lower() for c in columns}

    approved = [
        {"kind": o["kind"], "name": o["name"], "body": o["approved"]["body"], "o": o}
        for o in objects
        if o.get("approved") and o.get("state") == "active"
    ]
    for a in approved:
        body = a["body"]
        if a["kind"] == "metric":
            vocab.metrics[a["name"]] = Metric(a["name"], a["o"]["approved_revision"], body)
        elif a["kind"] == "dimension":
            cols = [body["column"]] if body.get("column") else list(body.get("levels", []))
            vocab.dimensions[a["name"]] = Dimension(
                a["name"], body["dataset"], cols, body.get("description", "")
            )
        elif a["kind"] == "column":
            if body.get("description"):
                vocab.descriptions.setdefault(body["dataset"], {})[body["column"]] = body[
                    "description"
                ]

        elif a["kind"] == "context":
            vocab.context.append(body.get("description", ""))
    # Approved as personal data counts at once, before it is written to the catalog.
    for dataset, columns in semantic.approved_pii(objects).items():
        vocab.pii.setdefault(dataset, set()).update(columns)
    vocab.terms = semantic.synonym_terms(
        [{"kind": a["kind"], "name": a["name"], "body": a["body"]} for a in approved]
    )
    vocab.relationships = [dict(r) for r in relationships if r.get("status") == "confirmed"]
    return vocab
