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

Insights with their evidence (ADR 0008 §5): trends and anomalies of a data product's
approved metrics, computed by code from a certified answer — never guessed by a model.

* **trend**: the least-squares slope over the periods, said as the change from the first
  to the last fitted value;
* **anomaly**: the last period's value against the earlier ones (z-score beyond
  :data:`Z_ANOMALY`).

Each insight carries the values it rests on, the SQL that produced them and the certified
run.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

Z_ANOMALY = 2.0
MIN_PERIODS = 4


def _series(answer: Dict[str, Any]) -> List[tuple]:
    result = answer.get("result") or {}
    rows = result.get("rows") or []
    if not rows or len(rows[0]) < 2:
        return []
    out = []
    for row in rows:
        try:
            out.append((row[0], float(row[-1])))
        except (TypeError, ValueError):
            continue
    return out


def trend(values: Sequence[float]) -> Dict[str, float]:
    n = len(values)
    xs = list(range(n))
    mx, my = sum(xs) / n, sum(values) / n
    denom = sum((x - mx) ** 2 for x in xs) or 1.0
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, values, strict=True)) / denom
    start, end = my + slope * (0 - mx), my + slope * (n - 1 - mx)
    change = (end - start) / abs(start) if start else 0.0
    return {"slope": slope, "fitted_start": start, "fitted_end": end, "relative_change": change}


def anomaly(values: Sequence[float]) -> Optional[Dict[str, float]]:
    earlier, last = list(values[:-1]), values[-1]
    if len(earlier) < MIN_PERIODS - 1:
        return None
    mean = sum(earlier) / len(earlier)
    std = math.sqrt(sum((v - mean) ** 2 for v in earlier) / len(earlier))
    if std == 0:
        return None
    z = (last - mean) / std
    return {"z": z, "mean": mean, "std": std, "last": last} if abs(z) >= Z_ANOMALY else None


def insights_of(
    metric: str, answer: Dict[str, Any], provenance: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """The insights a metric's trend answer supports (none when there are too few periods)."""
    series = _series(answer)
    if len(series) < MIN_PERIODS:
        return []
    periods = [str(p) for p, _ in series]
    values = [v for _, v in series]
    evidence = {
        "periods": periods,
        "values": values,
        "sql": (answer.get("query") or {}).get("sql"),
        **provenance,
    }
    out: List[Dict[str, Any]] = []
    t = trend(values)
    if abs(t["relative_change"]) >= 0.05:
        direction = "up" if t["slope"] > 0 else "down"
        out.append({
            "kind": "trend", "metric": metric, "direction": direction,
            "sentence": f"{metric} trends {direction}: about {abs(t['relative_change']):.0%} from {periods[0]} to {periods[-1]}.",
            "measures": t, "evidence": evidence,
        })  # fmt: skip
    a = anomaly(values)
    if a:
        side = "above" if a["z"] > 0 else "below"
        out.append({
            "kind": "anomaly", "metric": metric,
            "sentence": f"{metric} in {periods[-1]} ({a['last']:,.2f}) is far {side} its usual level ({a['mean']:,.2f} ± {a['std']:,.2f}).",
            "measures": a, "evidence": evidence,
        })  # fmt: skip
    return out
