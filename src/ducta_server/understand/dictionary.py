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


The data dictionary: one row per column, from what is known about it.

It joins the catalog (dataset description, ``metadata.pii``, quality checks), the latest
profile (type, missing values, examples), discovery (role), the approved ``column``
definitions (description, classification, role, rules), approved ``rule`` definitions
and confirmed relationships. Only **approved** definitions count as the meaning; a
pending one is shown as pending, never as the answer.
"""

from __future__ import annotations

import csv
import io
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from ducta_server.understand.discovery import roles_of

#: Shown instead of the examples of a personal-data column.
HIDDEN = "(hidden: personal data)"
EXAMPLES = 3


def _attr(entry: Any, key: str, default: Any = None) -> Any:
    if isinstance(entry, Mapping):
        return entry.get(key, default)
    return getattr(entry, key, default)


def _checks_by_column(entry: Any) -> Dict[str, List[str]]:
    """``{column: ["null_rate", "range"…]}`` from a catalog entry's quality block."""
    quality = _attr(entry, "quality")
    checks = _attr(quality, "checks", {}) if quality is not None else {}
    out: Dict[str, List[str]] = {}
    for name, params in (checks or {}).items():
        params = params if isinstance(params, Mapping) else {}
        label = str(params.get("type") or name)
        columns = list(params.get("columns") or []) + (
            [params["column"]] if isinstance(params.get("column"), str) else []
        )
        for column in columns:
            out.setdefault(str(column), []).append(label)
    return out


def _approved(objects: Iterable[Mapping[str, Any]], kind: str) -> List[Mapping[str, Any]]:
    return [
        o for o in objects if o["kind"] == kind and o.get("approved") and o["state"] != "deprecated"
    ]


def build(
    catalog: Mapping[str, Any],
    profiles: Mapping[str, Mapping[str, Any]],
    objects: Sequence[Mapping[str, Any]],
    relationships: Sequence[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    """The dictionary rows of every profiled dataset, in catalog order."""
    column_defs = {
        (o["approved"]["body"]["dataset"], o["approved"]["body"]["column"]): o
        for o in _approved(objects, "column")
    }
    pending_defs = {
        (o["current"]["body"].get("dataset"), o["current"]["body"].get("column")): o
        for o in objects
        if o["kind"] == "column"
        and o.get("current")
        and o["current"]["status"] in ("draft", "suggested")
    }
    rules: Dict[str, List[str]] = {}
    for o in _approved(objects, "rule"):
        body = o["approved"]["body"]
        if body.get("dataset"):
            rules.setdefault(body["dataset"], []).append(o["name"])
    links: Dict[tuple, List[str]] = {}
    for r in relationships:
        if r["status"] != "confirmed":
            continue
        # A composite key names its columns "a, b": each of them shows the link.
        for column in r["from_column"].split(", "):
            links.setdefault((r["from_dataset"], column), []).append(
                f"→ {r['to_dataset']}.{r['to_column']}"
            )
        for column in r["to_column"].split(", "):
            links.setdefault((r["to_dataset"], column), []).append(
                f"← {r['from_dataset']}.{r['from_column']}"
            )

    rows: List[Dict[str, Any]] = []
    for dataset in [d for d in catalog if d in profiles] + sorted(set(profiles) - set(catalog)):
        profile = (
            profiles[dataset]["profile"] if "profile" in profiles[dataset] else profiles[dataset]
        )
        entry = catalog.get(dataset, {})
        metadata = _attr(entry, "metadata", {}) or {}
        pii = {str(c).lower() for c in (metadata.get("pii") or [])}
        checks = _checks_by_column(entry)
        discovered = roles_of(dict(profile))
        rows_total = int(profile.get("row_count") or 0)
        for column in profile.get("columns", []):
            name = column["name"]
            definition = column_defs.get((dataset, name))
            body = definition["approved"]["body"] if definition else {}
            pending = pending_defs.get((dataset, name))
            is_pii = name.lower() in pii or column.get("pii") or body.get("classification") == "pii"
            examples = (
                [HIDDEN]
                if is_pii
                else [str(v) for v in list(column.get("top_values") or {})[:EXAMPLES]]
            )
            column_rules = list(checks.get(name, [])) + list(body.get("rules", []))
            rows.append(
                {
                    "dataset": dataset,
                    "dataset_description": _attr(entry, "description") or "",
                    "column": name,
                    "type": column.get("dtype"),
                    "kind": column.get("kind"),
                    "role": body.get("role") or discovered.get(name, {}).get("role"),
                    "description": body.get("description") or "",
                    "description_status": "approved"
                    if definition
                    else ("pending" if pending else "none"),
                    "classification": body.get("classification") or ("pii" if is_pii else None),
                    "examples": examples,
                    "null_rate": column.get("null_rate"),
                    "null_count": column.get("null_count"),
                    "distinct_count": column.get("distinct_count"),
                    "rows": rows_total,
                    "rules": column_rules,
                    "dataset_rules": rules.get(dataset, []),
                    "relationships": links.get((dataset, name), []),
                    "definition_id": (definition or pending or {}).get("id"),
                }
            )
    return rows


_EXPORTED = ("dataset", "column", "type", "role", "description", "classification", "examples",
             "null_rate", "distinct_count", "rules", "relationships")  # fmt: skip


def _cell(value: Any) -> str:
    if isinstance(value, list):
        return "; ".join(str(v) for v in value)
    return "" if value is None else str(value)


def to_csv(rows: List[Dict[str, Any]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(_EXPORTED)
    for row in rows:
        writer.writerow([_safe_csv(_cell(row.get(k))) for k in _EXPORTED])
    return out.getvalue()


def _safe_csv(text: str) -> str:
    """A cell a spreadsheet will not run as a formula (=, +, -, @ at the start)."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def to_markdown(rows: List[Dict[str, Any]], title: Optional[str] = None) -> str:
    lines = [f"# {title or 'Data dictionary'}", ""]
    current = None
    for row in rows:
        if row["dataset"] != current:
            current = row["dataset"]
            lines += ["", f"## {current}", ""]
            if row["dataset_description"]:
                lines += [row["dataset_description"], ""]
            lines += [
                "| Column | Type | Role | Description | Classification | Missing | Examples | Rules | Relationships |",
                "|---|---|---|---|---|---|---|---|---|",
            ]
        missing = "" if row["null_rate"] is None else f"{row['null_rate']:.1%}"
        cells = [row["column"], row["type"], row["role"], row["description"], row["classification"],
                 missing, row["examples"], row["rules"], row["relationships"]]  # fmt: skip
        lines.append("| " + " | ".join(_cell(c).replace("|", "\\|") for c in cells) + " |")
    return "\n".join(lines).strip() + "\n"
