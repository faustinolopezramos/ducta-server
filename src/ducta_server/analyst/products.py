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

Data products (Horizon 2): a certified output published for analysis. What
may be read of one, and how fresh it is, comes from Ducta's run certificates
(:mod:`ducta_server.trust.freshness`); a question over a product reads that dataset only and
names the certified run its answer came from.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from ducta_server.analyst import answering
from ducta_server.analyst.insights import insights_of
from ducta_server.analyst.plan import parse_plan


class NotCertified(Exception):
    """The dataset has no certified run: nothing of it may be analysed yet."""

    def __init__(self, dataset: str) -> None:
        self.message = f"{dataset} has no certified run: certify one first."
        super().__init__(self.message)


def freshness(root: Path, env: str, dataset: str) -> Dict[str, Any]:
    """The newest run that wrote *dataset* and the newest certified one (Ducta's)."""
    from ducta_server.trust.freshness import dataset_freshness

    return dict(dataset_freshness(root, env, dataset))


class ChangedSinceCertified(NotCertified):
    """The dataset's files are no longer the certified run's: answering from them would
    label uncertified data as certified."""

    def __init__(self, dataset: str, run_id: str) -> None:
        super().__init__(dataset)
        self.message = (
            f"{dataset} changed after its certified run {run_id}: certify the newer run "
            "to analyse it."
        )
        self.args = (self.message,)


def require_certified(dataset: str, fresh: Dict[str, Any]) -> Dict[str, Any]:
    """The certified run of *fresh*; raises :class:`NotCertified` when there is none, and
    :class:`ChangedSinceCertified` when the files now there are not that run's."""
    if not fresh.get("certified"):
        raise NotCertified(dataset)
    if not fresh.get("current_is_certified", True):
        raise ChangedSinceCertified(dataset, str(fresh["certified"].get("run_id")))
    return dict(fresh["certified"])


def warnings(product: Dict[str, Any], fresh: Dict[str, Any]) -> List[str]:
    """What a reader must know: a newer run not certified, or data older than expected."""
    out = []
    if fresh.get("newer_uncertified"):
        out.append(
            f"A newer run of {product['dataset']} is not certified; it did not change the "
            "certified data shown here."
        )
    expected = product.get("freshness_hours")
    stale = fresh.get("stale_hours")
    if expected and stale and stale > expected:
        out.append(
            f"{product['name']} is older than expected ({stale:.0f} h; expected within {expected:.0f} h)."
        )
    return out


def restrict(scope: answering.Scope, product: Dict[str, Any]) -> answering.Scope:
    """*scope* allowed to read the product's dataset only."""
    scope.allowed_datasets = frozenset({product["dataset"]})
    return scope


def with_provenance(
    answer: Dict[str, Any], product: Dict[str, Any], fresh: Dict[str, Any]
) -> Dict[str, Any]:
    """*answer* naming the product and certified run it came from, with its warnings."""
    answer["provenance"] = {
        "data_product": product["name"],
        "dataset": product["dataset"],
        "certified_run": fresh.get("certified"),
    }
    answer["warnings"] = list(answer.get("warnings") or []) + warnings(product, fresh)
    return answer


def answer_plan(
    product: Dict[str, Any], plan: Dict[str, Any], scope: answering.Scope, fresh: Dict[str, Any]
) -> Dict[str, Any]:
    """*plan* answered over the product's certified dataset only."""
    require_certified(product["dataset"], fresh)
    answer = answering.answer_plan(parse_plan(plan), restrict(scope, product))
    return with_provenance(answer, product, fresh)


def insights(
    product: Dict[str, Any], scope: answering.Scope, fresh: Dict[str, Any]
) -> Dict[str, Any]:
    """Trends and anomalies of each of the product's metrics, by month, with evidence."""
    found: List[Dict[str, Any]] = []
    skipped: Dict[str, str] = {}
    for metric in product.get("metrics") or []:
        plan = {"intent": "trend", "metrics": [metric], "grain": "month",
                "period": {"relative": "all_time"}}  # fmt: skip
        try:
            answer = answer_plan(product, plan, scope, fresh)
        except Exception as e:  # noqa: BLE001 — one metric's problem is reported, not fatal
            skipped[metric] = str(getattr(e, "message", None) or e)
            continue
        found += insights_of(metric, answer, answer["provenance"])
    return {"data_product": product["name"], "insights": found, "skipped": skipped}
