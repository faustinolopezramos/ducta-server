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


Write approved definitions into the project, where Ducta's pipelines read them.

Only **approved** revisions are written, and only what Ducta understands: column
descriptions (``metadata.columns``), personal-data columns (``metadata.pii``, only
added to), the entity a dataset holds (``metadata.entity``), and the quality checks of
approved rules (``quality.checks.rule_<name>``). :func:`plan` says what would change;
the route shows it and then writes it through Ducta's project store, which validates
the whole project before keeping anything.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Sequence, Tuple

from ducta_server.understand.dictionary import _attr


def _approved(objects: Sequence[Mapping[str, Any]], kind: str) -> List[Mapping[str, Any]]:
    return [
        o for o in objects if o["kind"] == kind and o.get("approved") and o["state"] == "active"
    ]


def rule_key(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:60] or "rule"
    return f"rule_{slug}"


def plan(
    catalog: Mapping[str, Any], objects: Sequence[Mapping[str, Any]]
) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    """``(updates per dataset, readable changes, notes)``; only what differs from now."""
    updates: Dict[str, Dict[str, Any]] = {}
    changes: List[Dict[str, Any]] = []
    notes: List[str] = []

    def metadata(dataset: str) -> Dict[str, Any]:
        return dict(_attr(catalog[dataset], "metadata", {}) or {})

    def change(dataset: str, what: str, before: Any, after: Any, patch: Dict[str, Any]) -> None:
        _merge(updates.setdefault(dataset, {}), patch)
        changes.append({"dataset": dataset, "what": what, "before": before, "after": after})

    for o in _approved(objects, "column"):
        body = o["approved"]["body"]
        dataset, column = body["dataset"], body["column"]
        if dataset not in catalog:
            notes.append(f"{dataset} is not in the catalog: '{o['name']}' is not written")
            continue
        meta = metadata(dataset)
        described = dict(meta.get("columns") or {})
        if body.get("description") and described.get(column) != body["description"]:
            change(dataset, f"description of {column}", described.get(column), body["description"],
                   {"metadata": {"columns": {column: body["description"]}}})  # fmt: skip
        pii = list(meta.get("pii") or [])
        if body.get("classification") == "pii" and column not in pii:
            pending = updates.get(dataset, {}).get("metadata", {}).get("pii", pii)
            change(dataset, f"{column} is personal data", None, "pii",
                   {"metadata": {"pii": [*pending, column]}})  # fmt: skip
    for o in _approved(objects, "entity"):
        body = o["approved"]["body"]
        dataset = body["dataset"]
        if dataset not in catalog:
            notes.append(f"{dataset} is not in the catalog: entity '{o['name']}' is not written")
            continue
        if metadata(dataset).get("entity") != o["name"]:
            change(dataset, "entity", metadata(dataset).get("entity"), o["name"],
                   {"metadata": {"entity": o["name"]}})  # fmt: skip
    for o in _approved(objects, "rule"):
        body = o["approved"]["body"]
        if not body.get("check"):
            continue
        dataset = body["dataset"]
        if dataset not in catalog:
            notes.append(f"{dataset} is not in the catalog: rule '{o['name']}' is not written")
            continue
        ((check, params),) = body["check"].items()
        entry = {"type": check, **params}
        quality = _attr(catalog[dataset], "quality")
        existing = (_attr(quality, "checks", {}) or {}) if quality is not None else {}
        key = rule_key(o["name"])
        if dict(existing.get(key) or {}) != entry:
            change(dataset, f"quality check {key}", existing.get(key), entry,
                   {"quality": {"checks": {key: entry}}})  # fmt: skip
    return updates, changes, notes


def _merge(target: Dict[str, Any], patch: Mapping[str, Any]) -> None:
    for key, value in patch.items():
        if isinstance(value, Mapping) and isinstance(target.get(key), dict):
            _merge(target[key], value)
        else:
            target[key] = dict(value) if isinstance(value, Mapping) else value
