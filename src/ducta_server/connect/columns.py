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

Column types, said for people. What a type *is* (its kind) is Ducta's
(:mod:`ducta_server.connect.land.values`); the words the interface shows for each kind are the
platform's.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Tuple

from ducta_server.connect.land.values import describe as _describe
from ducta_server.connect.land.values import jsonable, kind_of, rows_of, unique_names

__all__ = ["LABELS", "describe", "jsonable", "kind_of", "labelled", "rows_of", "unique_names"]

#: kind -> the label the interface shows.
LABELS: Dict[str, str] = {
    "text": "Text",
    "integer": "Whole number",
    "decimal": "Decimal",
    "date": "Date",
    "datetime": "Date & time",
    "time": "Time",
    "boolean": "Yes/No",
    "binary": "Binary",
}


def describe(columns: Iterable[Tuple[str, Any]]) -> List[Dict[str, str]]:
    """``[{"name", "type", "kind", "label"}]`` for ``(name, type)`` pairs."""
    return [{**c, "label": LABELS[c["kind"]]} for c in _describe(columns)]


def labelled(value: Any) -> Any:
    """*value* with a ``label`` on every column description (``{"name", "kind"}``) inside it,
    however deep: what Ducta returns, ready for the interface."""
    if isinstance(value, list):
        return [labelled(v) for v in value]
    if isinstance(value, dict):
        out = {k: labelled(v) for k, v in value.items()}
        if "name" in out and out.get("kind") in LABELS and "label" not in out:
            out["label"] = LABELS[out["kind"]]
        return out
    return value
