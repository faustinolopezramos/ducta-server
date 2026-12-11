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

The analytic plan: what a question asks, in the words of the approved semantic model.

A plan is data. A model writes it (or a person, through the API); it is validated
here, its names are resolved against the approved model (:mod:`.resolve`), and only
then compiled to SQL by code (:mod:`.compile`). A model never writes SQL (ADR 0002).
"""

from __future__ import annotations

from datetime import date
from typing import Any, List, Literal, Mapping, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ducta_server.understand.semantic import Filter, InvalidBody, _problem

INTENTS = ("value", "ranking", "breakdown", "trend", "compare", "share")
RELATIVE_PERIODS = (
    "today", "yesterday", "this_week", "last_week", "this_month", "last_month",
    "this_quarter", "last_quarter", "this_year", "last_year",
    "last_7_days", "last_30_days", "last_90_days", "last_12_months", "all_time",
)  # fmt: skip
GRAINS = ("day", "week", "month", "quarter", "year")
#: The most rows an answer returns; a plan may ask for fewer.
MAX_ROWS = 1000
#: Rows of a ranking when the question gives no number ("which products sell most").
DEFAULT_RANKING = 10


class Period(BaseModel):
    """``relative`` ("this_month"), or ``start`` and optionally ``end`` (both inclusive)."""

    model_config = ConfigDict(extra="forbid")

    relative: Optional[
        Literal[
            "today", "yesterday", "this_week", "last_week", "this_month", "last_month",
            "this_quarter", "last_quarter", "this_year", "last_year",
            "last_7_days", "last_30_days", "last_90_days", "last_12_months", "all_time",
        ]
    ] = None  # fmt: skip
    start: Optional[date] = None
    end: Optional[date] = None

    @model_validator(mode="after")
    def _one_shape(self) -> "Period":
        if bool(self.relative) == bool(self.start):
            raise ValueError("give either relative, or start (and optionally end)")
        if self.end and not self.start:
            raise ValueError("end needs a start")
        if self.start and self.end and self.end < self.start:
            raise ValueError("end is before start")
        return self


class AnalyticPlan(BaseModel):
    """One question, as metrics sliced by dimensions over a period."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    intent: Literal["value", "ranking", "breakdown", "trend", "compare", "share"]
    metrics: List[str] = Field(min_length=1, max_length=5)
    #: Approved dimension names, or ``dataset.column`` of a profiled dataset.
    dimensions: List[str] = Field(default_factory=list, max_length=3)
    #: ``column`` is a dimension name or ``dataset.column``; operators are a closed list.
    filters: List[Filter] = Field(default_factory=list, max_length=20)
    period: Optional[Period] = None
    compare_to: Optional[Literal["previous_period", "previous_year"]] = None
    grain: Optional[Literal["day", "week", "month", "quarter", "year"]] = None
    sort_by: Optional[Literal["metric", "change", "dimension"]] = None
    #: Unset: the highest values first for a metric or a change, A to Z for a dimension.
    order: Optional[Literal["desc", "asc"]] = None
    limit: Optional[int] = Field(default=None, ge=1, le=MAX_ROWS)

    @model_validator(mode="after")
    def _consistent(self) -> "AnalyticPlan":
        if self.intent == "trend" and not self.grain:
            self.grain = "month"
        if self.intent in ("ranking", "breakdown", "share") and not self.dimensions:
            raise ValueError(f"a {self.intent} needs a dimension to rank or split by")
        if self.intent == "compare" and not self.compare_to:
            raise ValueError("a comparison needs compare_to (previous_period or previous_year)")
        if self.compare_to and not self.period:
            raise ValueError("compare_to needs a period to compare")
        if self.compare_to and self.grain:
            raise ValueError("a trend (grain) already shows every period; leave compare_to out")
        if self.sort_by == "change" and not self.compare_to:
            raise ValueError("sorting by change needs compare_to")
        if self.intent == "share" and len(self.metrics) != 1:
            raise ValueError("a share splits one metric")
        return self

    def descending(self) -> bool:
        """Whether the main sort runs from the highest value (the default but by dimension)."""
        if self.order:
            return self.order == "desc"
        return self.sort_by != "dimension"

    def row_limit(self) -> int:
        """The ``LIMIT`` the answer asks for, never above :data:`MAX_ROWS`."""
        if self.limit:
            return min(self.limit, MAX_ROWS)
        return DEFAULT_RANKING if self.intent == "ranking" else MAX_ROWS


class InvalidPlan(InvalidBody):
    """A plan that does not fit the schema; ``problems`` say where."""


def parse_plan(data: Mapping[str, Any]) -> AnalyticPlan:
    """*data* validated as a plan; raises :class:`InvalidPlan` listing every problem."""
    if not isinstance(data, Mapping):
        raise InvalidPlan(["the plan is not a JSON object"])
    try:
        return AnalyticPlan.model_validate(dict(data))
    except ValidationError as e:
        raise InvalidPlan([_problem(err) for err in e.errors()]) from e
