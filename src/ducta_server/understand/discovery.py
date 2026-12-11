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


Discovery: what each column is, which columns identify a row, and how tables relate.

Everything here is a **suggestion with its evidence** (ADR 0003 §2): a person confirms
or rejects it. The rules are deliberately plain so the evidence can say why:

* a column's role comes from its type, cardinality, name and value shape;
* a key is a column (or a pair) that is unique and complete on the **whole** dataset,
  checked in DuckDB, not just on the profile's sample;
* a relationship ``A.x → B.k`` needs ``k`` to be a key of ``B``; its confidence is
  ``0.6 · inclusion + 0.3 · name + 0.1 · type``, where inclusion is the share of
  ``x``'s distinct values found in ``k``;
* what the source database itself **declares** (primary and foreign keys of imported
  tables, :func:`declared_from_sources`) comes first, with confidence 1 and the evidence
  "declared by the database". It is still a suggestion: a person confirms it.
"""

from __future__ import annotations

import difflib
import re
from itertools import combinations
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ducta_server.understand.errors import UnderstandError
from ducta_server.understand.reader import DatasetFiles, Reader, locate

ROLES = ("identifier", "date", "category", "metric", "text", "boolean")

#: Below these a relationship is not worth anyone's time.
MIN_CONFIDENCE = 0.5
MIN_INCLUSION = 0.5
#: Key pairs tried per dataset, and relationship pairs measured per discovery.
MAX_KEY_PAIRS = 15
MAX_INCLUSION_CHECKS = 300
SIMILAR_NAMES = 0.85

_ID_TOKENS = {"id", "ids", "cod", "codigo", "code", "key", "fk", "pk", "uuid", "guid", "ref",
              "num", "no", "nro", "numero", "number", "sku", "nif", "dni", "cif"}  # fmt: skip
_DATE_HINTS = ("fecha", "date", "dia", "day", "time", "hora", "timestamp", "created", "updated",
               "_at", "periodo", "period", "mes", "month", "year", "anio")  # fmt: skip
_METRIC_HINTS = ("importe", "amount", "total", "precio", "price", "cost", "coste", "cantidad",
                 "qty", "quantity", "unidades", "units", "revenue", "venta", "sales", "margen",
                 "margin", "descuento", "discount", "tax", "iva", "impuesto", "saldo", "balance",
                 "peso", "weight", "score", "rate", "tasa", "valor", "value")  # fmt: skip
_BOOLEAN_VALUES = {"true", "false", "si", "sí", "no", "yes", "y", "n", "s", "0", "1", "t", "f"}


# ── roles ────────────────────────────────────────────────────────────────────


def _tokens(name: str) -> List[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return [t for t in re.split(r"[^a-z0-9]+", spaced.lower()) if t]


def _named_like_id(name: str) -> bool:
    return any(t in _ID_TOKENS for t in _tokens(name))


def column_role(column: Dict[str, Any], row_count: int) -> Dict[str, Any]:
    """``{"role", "confidence", "reasons"}`` for one profiled column."""
    name = str(column.get("name", ""))
    lowered = name.lower()
    kind = column.get("kind")
    distinct = column.get("distinct_count")
    nonnull = max(row_count - int(column.get("null_count") or 0), 0)
    ratio = (distinct / nonnull) if (distinct is not None and nonnull) else 1.0
    tops = {str(v).strip().lower() for v in (column.get("top_values") or {})}

    def role(r: str, confidence: float, *reasons: str) -> Dict[str, Any]:
        return {"role": r, "confidence": round(confidence, 2), "reasons": list(reasons)}

    if kind == "boolean" or (distinct == 2 and tops and tops <= _BOOLEAN_VALUES):
        return role("boolean", 0.9, "two values: yes/no")
    if kind == "temporal":
        return role("date", 0.95, f"stored as a date ({column.get('dtype')})")
    if column.get("looks_like") == "date":
        return role("date", 0.8, "the text values are dates")
    if _named_like_id(name):
        if ratio >= 0.5 or column.get("is_key_candidate"):
            return role("identifier", 0.9, "named like an identifier", "mostly distinct values")
        return role("identifier", 0.75, "named like an identifier")
    if column.get("pii") and kind == "categorical":
        return role("text", 0.7, "personal data")
    words = any(" " in v or "@" in v for v in tops)
    if column.get("is_key_candidate") and kind in ("categorical",) and nonnull > 1 and not words:
        return role("identifier", 0.75, "every value is different and none is missing")
    if (
        any(h in lowered for h in _DATE_HINTS)
        and kind == "categorical"
        and column.get("looks_like")
    ):
        return role("date", 0.6, "named like a date")
    if kind == "numeric":
        dtype = str(column.get("dtype", "")).lower()
        if any(h in lowered for h in _METRIC_HINTS):
            return role("metric", 0.9, "a number named like an amount or quantity")
        if "int" in dtype and distinct is not None and distinct <= 20 and ratio <= 0.05:
            return role("category", 0.6, f"a whole number with only {distinct} values")
        if column.get("is_key_candidate") and "int" in dtype:
            return role("identifier", 0.6, "whole numbers, all different")
        return role("metric", 0.7, "a number")
    if column.get("looks_like") == "number":
        return role("metric", 0.5, "numbers stored as text")
    mean_length = column.get("mean_length") or 0
    if mean_length > 40:
        return role("text", 0.8, "long free text")
    if distinct is not None and (distinct <= 50 or ratio <= 0.05):
        return role("category", 0.8, f"{distinct} different values")
    return role("text", 0.6, "many different text values")


def roles_of(profile: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    rows = int(profile.get("row_count") or 0)
    return {c["name"]: column_role(c, rows) for c in profile.get("columns", [])}


# ── keys ─────────────────────────────────────────────────────────────────────


def _key(columns: List[str], confidence: float, *evidence: str) -> Dict[str, Any]:
    return {"columns": columns, "confidence": round(confidence, 2), "evidence": list(evidence)}


def key_candidates(
    profile: Dict[str, Any], roles: Dict[str, Dict[str, Any]], reader: Reader, i: int
) -> List[Dict[str, Any]]:
    """Columns, or pairs of columns, unique and complete over the whole dataset."""
    rows = int(profile.get("row_count") or 0)
    if rows == 0:
        return []
    found: List[Dict[str, Any]] = []
    for column in profile.get("columns", []):
        name = column["name"]
        if not column.get("is_key_candidate"):
            continue
        if roles.get(name, {}).get("role") not in ("identifier", "category", "text", "metric"):
            continue
        if profile.get("sampled") and reader.distinct_count(i, [name]) != rows:
            continue
        named = _named_like_id(name)
        found.append(
            _key(
                [name],
                0.9 if named else 0.7,
                f"all {rows:,} values are different and present",
                *(["named like an identifier"] if named else []),
            )  # fmt: skip
        )
    if found:
        return sorted(found, key=lambda k: -k["confidence"])
    columns = _columns(profile)

    def could_key(name: str, r: Dict[str, Any]) -> bool:
        if r["role"] in ("identifier", "category", "date"):
            return True
        # Whole numbers not named like an amount (order 7, line 2) often key together.
        dtype = str(columns.get(name, {}).get("dtype", "")).lower()
        return (
            r["role"] == "metric"
            and "int" in dtype
            and not any(h in name.lower() for h in _METRIC_HINTS)
        )

    candidates = [n for n, r in roles.items() if could_key(n, r)]
    for pair in islice_pairs(candidates):
        if reader.nonnull_count(i, pair) == rows and reader.distinct_count(i, pair) == rows:
            found.append(_key(list(pair), 0.6, f"together, {pair[0]} and {pair[1]} are unique"))
    return found


def islice_pairs(names: List[str]) -> List[Tuple[str, str]]:
    return list(combinations(names, 2))[:MAX_KEY_PAIRS]


# ── relationships ────────────────────────────────────────────────────────────


def same_word(a: str, b: str) -> bool:
    """Equal, or one is the other's plural (cliente/clientes, pais/paises, order/orders)."""
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    return len(short) >= 3 and long_ in (short + "s", short + "es")


def _table_leaf(dataset: str) -> str:
    return dataset.split(".")[-1]


def name_score(column: str, parent: str, key: str) -> float:
    """How much *column*'s name points at dataset *parent* or its *key* (0–1)."""
    core = [t for t in _tokens(column) if t not in _ID_TOKENS]
    table = _tokens(_table_leaf(parent))
    key_l = key.lower()
    if column.lower() == key_l and not set(_tokens(key)) <= _ID_TOKENS:
        return 1.0
    if core and len(core) == len(table) and all(map(same_word, core, table)):
        return 1.0
    if core and table and same_word(core[-1], table[-1]):
        return 0.9
    core_text = "_".join(core) or column.lower()
    best = max(
        difflib.SequenceMatcher(None, core_text, "_".join(table)).ratio(),
        difflib.SequenceMatcher(None, column.lower(), key_l).ratio() if key_l not in ("id",) else 0,
    )
    return round(best * 0.8, 2) if best >= 0.6 else 0.0


def type_score(child: Dict[str, Any], parent: Dict[str, Any]) -> float:
    a, b = child.get("kind"), parent.get("kind")
    if a == b:
        return 1.0
    numberish = {a, b} <= {"numeric", "categorical"} and "number" in (
        child.get("looks_like"),
        parent.get("looks_like"),
    )
    return 0.5 if numberish else 0.0


def _columns(profile: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {c["name"]: c for c in profile.get("columns", [])}


def relationship_candidates(
    profiles: Dict[str, Dict[str, Any]],
    roles: Dict[str, Dict[str, Dict[str, Any]]],
    keys: Dict[str, List[Dict[str, Any]]],
    reader: Reader,
    index: Dict[str, int],
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    checks = 0
    for child, child_profile in profiles.items():
        child_cols = _columns(child_profile)
        child_rows = int(child_profile.get("row_count") or 0)
        for parent, parent_keys in keys.items():
            if parent == child:
                continue
            parent_cols = _columns(profiles[parent])
            for key in parent_keys:
                if len(key["columns"]) != 1:
                    if checks < MAX_INCLUSION_CHECKS:
                        found = _composite(
                            child, child_profile, parent, key["columns"], reader, index
                        )
                        checks += 1 if found is not None else 0
                        if found:
                            out.append(found)
                    continue
                k = key["columns"][0]
                for name, column in child_cols.items():
                    role = roles[child].get(name, {}).get("role")
                    if role not in ("identifier", "category", "text") or column.get("pii"):
                        continue
                    tscore = type_score(column, parent_cols[k])
                    nscore = name_score(name, parent, k)
                    if tscore == 0 or (nscore == 0 and role != "identifier"):
                        continue
                    if checks >= MAX_INCLUSION_CHECKS:
                        return out
                    checks += 1
                    inc = reader.inclusion(index[child], name, index[parent], k)
                    if not inc["distinct"]:
                        continue
                    share = inc["found"] / inc["distinct"]
                    confidence = 0.6 * share + 0.3 * nscore + 0.1 * tscore
                    if share < MIN_INCLUSION or confidence < MIN_CONFIDENCE:
                        continue
                    one_to_one = column.get("distinct_count") == child_rows and child_rows > 0
                    evidence = [
                        f"{share:.1%} of the {inc['distinct']:,} distinct values of {name} "
                        f"exist in {parent}.{k}",
                        "the names point at each other" if nscore >= 0.9
                        else ("the names are alike" if nscore > 0 else "the names do not match"),
                        "same type" if tscore == 1 else "numbers on one side, text on the other",
                        "one row per value (one to one)" if one_to_one
                        else "many rows per value (many to one)",
                    ]  # fmt: skip
                    out.append(
                        {
                            "from_dataset": child,
                            "from_column": name,
                            "to_dataset": parent,
                            "to_column": k,
                            "cardinality": "one_to_one" if one_to_one else "many_to_one",
                            "confidence": round(confidence, 2),
                            "evidence": evidence,
                            "inclusion": round(share, 4),
                        }
                    )
    return sorted(out, key=lambda r: -r["confidence"])


def _composite(
    child: str, child_profile: Dict[str, Any], parent: str, keys: List[str], reader: Reader,
    index: Dict[str, int],
) -> Optional[Dict[str, Any]]:  # fmt: skip
    """``child``'s columns named like each column of ``parent``'s composite key, when their
    combinations exist in the key: ``None`` when the names do not line up (nothing measured)."""
    by_name = {c.lower(): c for c in _columns(child_profile)}
    columns = [by_name.get(k.lower()) for k in keys]
    if any(c is None for c in columns):
        return None
    cols = [c for c in columns if c is not None]
    inc = reader.inclusion_many(index[child], cols, index[parent], keys)
    if not inc["distinct"]:
        return {}
    share = inc["found"] / inc["distinct"]
    confidence = 0.6 * share + 0.3 + 0.1
    if share < MIN_INCLUSION or confidence < MIN_CONFIDENCE:
        return {}
    pair = ", ".join(cols)
    return {
        "from_dataset": child,
        "from_column": pair,
        "to_dataset": parent,
        "to_column": ", ".join(keys),
        "cardinality": "many_to_one",
        "confidence": round(confidence, 2),
        "evidence": [
            f"{share:.1%} of the {inc['distinct']:,} distinct combinations of ({pair}) exist in "
            f"{parent} ({', '.join(keys)})",
            "the column names are the same as the key's",
        ],
        "inclusion": round(share, 4),
    }


def _normal(name: str) -> str:
    return "_".join(_tokens(name))


def similar_columns(
    profiles: Dict[str, Dict[str, Any]], roles: Dict[str, Dict[str, Dict[str, Any]]]
) -> List[Dict[str, Any]]:
    """Columns of different datasets with near-identical names and the same role."""
    items = [(d, c, _normal(c)) for d, p in profiles.items() for c in _columns(p)]
    out = []
    for (d1, c1, n1), (d2, c2, n2) in combinations(items, 2):
        if d1 == d2 or not n1 or not n2:
            continue
        score = difflib.SequenceMatcher(None, n1, n2).ratio()
        if score < SIMILAR_NAMES or roles[d1][c1]["role"] != roles[d2][c2]["role"]:
            continue
        out.append(
            {
                "a": f"{d1}.{c1}",
                "b": f"{d2}.{c2}",
                "similarity": round(score, 2),
                "role": roles[d1][c1]["role"],
            }  # fmt: skip
        )
    return sorted(out, key=lambda s: -s["similarity"])[:200]


# ── the whole project ────────────────────────────────────────────────────────


def declared_from_sources(sources: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Keys and relationships the source databases declare, as discovery candidates.

    *sources* are CONNECT's records: each imported table (``details.tables``) carries the
    ``keys`` its database declared. A foreign key becomes a relationship only when the
    table it references was imported from the same source.
    """
    keys: Dict[str, List[Dict[str, Any]]] = {}
    relationships: List[Dict[str, Any]] = []
    for source in sources:
        tables = (source.get("details") or {}).get("tables") or []
        by_name = {
            ((t.get("schema") or "").lower(), str(t.get("table") or "").lower()): t["dataset"]
            for t in tables
            if t.get("dataset") and t.get("table")
        }
        for t in tables:
            dataset, declared = t.get("dataset"), t.get("keys") or {}
            if not dataset:
                continue
            primary = declared.get("primary_key") or []
            if primary:
                keys.setdefault(dataset, []).append(
                    _key(list(primary), 1.0, "declared by the database as the primary key")
                )
            for fk in declared.get("foreign_keys") or []:
                ref = fk.get("references") or {}
                target = by_name.get(
                    ((ref.get("schema") or t.get("schema") or "").lower(),
                     str(ref.get("table") or "").lower())
                )  # fmt: skip
                if target is None:
                    continue
                where = ".".join(p for p in (ref.get("schema"), ref.get("table")) if p)
                relationships.append(
                    {
                        "from_dataset": dataset,
                        "from_column": ", ".join(fk["columns"]),
                        "to_dataset": target,
                        "to_column": ", ".join(ref.get("columns") or []),
                        "cardinality": "many_to_one",
                        "confidence": 1.0,
                        "evidence": [
                            f"declared by the database as a foreign key of "
                            f"{t.get('table')} referencing {where}"
                        ],
                        "declared": True,
                    }
                )
    return {"keys": keys, "relationships": relationships}


def _merge_declared(
    found: Dict[str, Any], declared: Optional[Dict[str, Any]], datasets: List[str]
) -> None:
    """Put what the database declares first; drop inferred duplicates of it."""
    if not declared:
        return
    known = set(datasets)
    for dataset, items in (declared.get("keys") or {}).items():
        if dataset not in known:
            continue
        inferred = [
            k for k in found["keys"].get(dataset, [])
            if k["columns"] not in [d["columns"] for d in items]
        ]  # fmt: skip
        found["keys"][dataset] = [*items, *inferred]
    rels = [
        r for r in declared.get("relationships") or []
        if r["from_dataset"] in known and r["to_dataset"] in known
    ]  # fmt: skip
    same = {(r["from_dataset"], r["from_column"], r["to_dataset"], r["to_column"]) for r in rels}
    found["relationships"] = rels + [
        r for r in found["relationships"]
        if (r["from_dataset"], r["from_column"], r["to_dataset"], r["to_column"]) not in same
    ]  # fmt: skip


def discover(
    project_root: Path,
    env: str,
    profiles: Dict[str, Dict[str, Any]],
    declared: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Roles, keys, relationships and similar columns of the profiled datasets.

    *declared* (:func:`declared_from_sources`) adds what the source databases declare,
    for the datasets profiled here.
    """
    skipped: List[Dict[str, str]] = []
    located: List[DatasetFiles] = []
    usable: Dict[str, Dict[str, Any]] = {}
    for name, profile in sorted(profiles.items()):
        try:
            located.append(locate(project_root, env, name))
        except UnderstandError as e:
            skipped.append({"dataset": name, "reason": e.message})
            continue
        usable[name] = profile
    roles = {name: roles_of(p) for name, p in usable.items()}
    keys: Dict[str, List[Dict[str, Any]]] = {}
    relationships: List[Dict[str, Any]] = []
    if located:
        with Reader(located) as reader:
            index = {d.name: i for i, d in enumerate(located)}
            for name, profile in usable.items():
                keys[name] = key_candidates(profile, roles[name], reader, index[name])
            relationships = relationship_candidates(usable, roles, keys, reader, index)
    found = {
        "roles": roles,
        "keys": keys,
        "relationships": relationships,
        "similar": similar_columns(usable, roles),
        "skipped": skipped,
    }
    _merge_declared(found, declared, list(usable))
    return found


def find(items: List[Dict[str, Any]], **match: Any) -> Optional[Dict[str, Any]]:
    """The first of *items* whose fields equal *match* (a test and route helper)."""
    return next((i for i in items if all(i.get(k) == v for k, v in match.items())), None)
