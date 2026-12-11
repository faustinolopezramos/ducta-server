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


AI suggestions for the semantic model: proposals for people to review, never definitions.

What the model receives (ADR 0003 §2): dataset and column names, types, roles and
profile **statistics** (counts, missing values, ranges of non-personal numbers), the
relationships discovery found, the catalog's descriptions, and the names of what is
already defined — all through Ducta's redaction (``ducta.redact_text``). It never receives rows, any value of
a personal-data column, or credentials. The few most frequent values of a non-personal
**category** column (at most 20 distinct values) are included, because a metric's
filter is written with them ("estado = devuelto").

What comes back is JSON checked against the semantic model's own schema and against
the data: anything that does not fit is dropped and reported. The caller stores what
remains as ``suggested`` revisions; nothing here can approve anything.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ducta_server.understand import semantic

#: Category values shown to the model: only short lists, each value cut short.
_MAX_CATEGORY_VALUES = 20
_MAX_VALUE_CHARS = 40
_MAX_ITEMS = 200

SYSTEM = """You help a business describe its data. You receive JSON facts about the \
tables of one project: columns, types, roles, statistics and relationships found by \
measuring the data. You never see rows.

Propose, in the language of the existing descriptions (else English):
- "columns": what each column means for the business, and its classification;
- "relationships": links between tables the facts support;
- "metrics": business metrics built ONLY from the columns given;
- "rules": business rules, with a Ducta quality check when one fits;
- "kpis": indicators over the metrics you propose or that exist.

Answer with ONE JSON object and nothing else:
{"columns": [{"dataset": str, "column": str, "description": str,
              "classification": "public|internal|sensitive|pii", "role": str}],
 "relationships": [{"from_dataset": str, "from_column": str, "to_dataset": str,
                    "to_column": str, "reason": str}],
 "metrics": [{"name": str, "description": str, "unit": str|null,
              "aggregation": "sum|count|count_distinct|avg|min|max", "dataset": str,
              "column": str|null, "filters": [{"column": str, "op": str, "value": ...}],
              "time_column": "<the date column that places a row in time>"|null}
             | {"name": str, "description": str, "expression": "[Metric A] / [Metric B]"}],
 "rules": [{"name": str, "description": str, "dataset": str|null,
            "check": {"<ducta check>": {...}}|null}],
 "kpis": [{"name": str, "metric": str, "target": number, "direction": "up|down",
           "period": "day|week|month|quarter|year", "description": str}]}

Rules: use only the dataset and column names in the facts, exactly as written. Do not \
guess what a number means when the name and statistics do not say it: leave it out. \
When two metrics could both be called the same word (invoiced vs collected), propose \
both with distinct names and say the difference. Filter operators: = != < <= > >= in \
not_in is_null not_null."""


def _clip(value: Any) -> str:
    from ducta import redact_text

    text = str(redact_text(str(value)))
    return text if len(text) <= _MAX_VALUE_CHARS else text[: _MAX_VALUE_CHARS - 1] + "…"


def facts(
    catalog: Mapping[str, Any],
    profiles: Mapping[str, Mapping[str, Any]],
    roles: Mapping[str, Mapping[str, Mapping[str, Any]]],
    relationships: Sequence[Mapping[str, Any]],
    objects: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    """What the model is allowed to see, as one JSON-ready object."""
    from ducta import redact_text

    from ducta_server.understand.dictionary import _attr
    from ducta_server.understand.semantic import approved_pii

    approved = approved_pii(objects)
    tables = []
    for dataset, profile in profiles.items():
        entry = catalog.get(dataset, {})
        metadata = _attr(entry, "metadata", {}) or {}
        pii = {str(c).lower() for c in metadata.get("pii") or []} | approved.get(dataset, set())
        columns = []
        for c in profile.get("columns", []):
            hidden = c.get("pii") or c["name"].lower() in pii
            item: Dict[str, Any] = {
                "name": c["name"],
                "type": c.get("dtype"),
                "role": roles.get(dataset, {}).get(c["name"], {}).get("role"),
                "null_rate": c.get("null_rate"),
                "distinct": c.get("distinct_count"),
            }
            if hidden:
                item["personal_data"] = True
            elif c.get("kind") == "numeric":
                item.update(min=c.get("minimum"), max=c.get("maximum"), mean=c.get("mean"))
            elif c.get("kind") == "temporal":
                item.update(first=c.get("min_text"), last=c.get("max_text"))
            elif (c.get("distinct_count") or _MAX_CATEGORY_VALUES + 1) <= _MAX_CATEGORY_VALUES:
                item["values"] = [_clip(v) for v in list(c.get("top_values") or {})]
            columns.append(item)
        tables.append(
            {
                "dataset": dataset,
                "description": redact_text(_attr(entry, "description") or ""),
                "rows": profile.get("row_count"),
                "columns": columns,
            }
        )
    return {
        "tables": tables,
        "relationships": [
            {k: r[k] for k in ("from_dataset", "from_column", "to_dataset", "to_column", "status")}
            for r in relationships
        ],
        "already_defined": sorted({f"{o['kind']}:{o['name']}" for o in objects}),
    }


def parse_answer(text: str) -> Dict[str, Any]:
    """The JSON object of a model's answer (code fences and prose around it tolerated)."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.MULTILINE)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("the model's answer has no JSON object")
    data = json.loads(cleaned[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("the model's answer is not a JSON object")
    return data


def _items(data: Mapping[str, Any], key: str) -> List[Mapping[str, Any]]:
    value = data.get(key) or []
    return (
        [v for v in value if isinstance(v, Mapping)][:_MAX_ITEMS] if isinstance(value, list) else []
    )


def check(
    data: Mapping[str, Any],
    columns: Mapping[str, Mapping[str, str]],
    existing_metrics: Mapping[str, Mapping[str, Any]],
) -> Tuple[List[Tuple[str, str, Dict[str, Any]]], List[Dict[str, Any]], List[str]]:
    """``(definitions as (kind, name, body), relationships, dropped)`` from a parsed answer."""
    definitions: List[Tuple[str, str, Dict[str, Any]]] = []
    links: List[Dict[str, Any]] = []
    dropped: List[str] = []
    metrics: Dict[str, Mapping[str, Any]] = dict(existing_metrics)

    def accept(kind: str, name: Any, raw: Mapping[str, Any]) -> None:
        label = f"{kind} '{name}'"
        if not isinstance(name, str) or not name.strip() or len(name) > 200:
            dropped.append(f"{kind}: no usable name")
            return
        try:
            body = semantic.parse_body(kind, raw)
            found = semantic.problems(kind, body, columns, metrics, name)
        except semantic.InvalidBody as e:
            found = e.problems
        if found:
            dropped.append(f"{label}: {'; '.join(found)}")
            return
        if kind == "metric":
            metrics[name.strip()] = body
        definitions.append((kind, name.strip(), body))

    for c in _items(data, "columns"):
        raw = {
            k: c[k]
            for k in ("dataset", "column", "description", "classification", "role")
            if c.get(k)
        }
        accept("column", f"{c.get('dataset')}.{c.get('column')}", raw)
    # Simple metrics first, so a derived one can name them.
    metric_items = sorted(_items(data, "metrics"), key=lambda m: bool(m.get("expression")))
    for m in metric_items:
        accept(
            "metric", m.get("name"), {k: v for k, v in m.items() if k != "name" and v is not None}
        )
    for r in _items(data, "rules"):
        accept("rule", r.get("name"), {k: v for k, v in r.items() if k != "name" and v is not None})
    for k in _items(data, "kpis"):
        accept("kpi", k.get("name"), {x: v for x, v in k.items() if x != "name" and v is not None})
    for r in _items(data, "relationships"):
        keys = ("from_dataset", "from_column", "to_dataset", "to_column")
        if not all(isinstance(r.get(k), str) for k in keys):
            dropped.append("relationship: incomplete")
            continue
        if r["from_column"] not in columns.get(r["from_dataset"], {}) or r[
            "to_column"
        ] not in columns.get(r["to_dataset"], {}):
            dropped.append(
                f"relationship {r['from_dataset']}.{r['from_column']} → {r['to_dataset']}.{r['to_column']}: "
                "a column that does not exist"
            )
            continue
        reason = str(r.get("reason") or "")[:300]
        links.append(
            {**{k: r[k] for k in keys}, "cardinality": "many_to_one", "confidence": None,
             "evidence": [f"proposed by a model: {reason}" if reason else "proposed by a model"]}
        )  # fmt: skip
    return definitions, links, dropped


def ask(provider: Any, facts_: Mapping[str, Any]) -> Tuple[Dict[str, Any], str]:
    """Send *facts_* to *provider*; ``(parsed answer, model name)``."""
    from ducta_server.ai.providers import ChatMessage

    completion = provider.complete(SYSTEM, [ChatMessage("user", json.dumps(facts_, default=str))])
    if completion.truncated:
        raise ValueError("the model's answer was cut short; ask for fewer tables at a time")
    return parse_answer(completion.text), completion.model


def provider_for(project_root: Any) -> Tuple[Any, Optional[str]]:
    """The configured provider, after the project's AI policy allows it."""
    from ducta_server.ai.config import load_config
    from ducta_server.ai.policy import require_allowed
    from ducta_server.ai.providers import make_provider

    config = load_config()
    require_allowed(project_root, config)
    return make_provider(config), getattr(config, "provider", None)
