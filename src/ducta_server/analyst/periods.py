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

Dates are computed here, never by a model: "this month" is the calendar month of the
server's date, and every answer shows the exact days it covers.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Dict, Optional

from ducta_server.analyst.plan import Period

_MONTHS = (
    "January", "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December",
)  # fmt: skip


@dataclass(frozen=True)
class Window:
    """``start`` included, ``end`` excluded; ``unit`` when it is one calendar unit."""

    start: date
    end: date
    unit: Optional[str] = None

    @property
    def last_day(self) -> date:
        return self.end - timedelta(days=1)

    @property
    def label(self) -> str:
        if self.unit == "month":
            return f"{_MONTHS[self.start.month - 1]} {self.start.year}"
        if self.unit == "quarter":
            return f"Q{(self.start.month - 1) // 3 + 1} {self.start.year}"
        if self.unit == "year":
            return str(self.start.year)
        if self.unit == "day":
            return self.start.isoformat()
        return f"{self.start.isoformat()} to {self.last_day.isoformat()}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "start": self.start.isoformat(),
            "end": self.last_day.isoformat(),
            "label": self.label,
        }


def _month_start(day: date, back: int = 0) -> date:
    index = day.year * 12 + day.month - 1 - back
    return date(index // 12, index % 12 + 1, 1)


def _add_months(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 + months
    year, month = index // 12, index % 12 + 1
    last = (_month_start(date(year, month, 1), -1) - timedelta(days=1)).day
    return date(year, month, min(day.day, last))


def _calendar_unit(start: date, end: date) -> Optional[str]:
    """``month``, ``quarter`` or ``year`` when [start, end) is exactly one of them: June 1
    to 30 compares with May, not with the 30 days before."""
    if start.day != 1 or end.day != 1:
        return None
    months = (end.year - start.year) * 12 + end.month - start.month
    if months == 1:
        return "month"
    if months == 3 and start.month in (1, 4, 7, 10):
        return "quarter"
    if months == 12 and start.month == 1:
        return "year"
    return None


def resolve(period: Optional[Period], today: date) -> Optional[Window]:
    """The days *period* covers on *today*; ``None`` for all time."""
    if period is None or period.relative == "all_time":
        return None
    if period.start:
        end = (period.end or today) + timedelta(days=1)
        return Window(period.start, end, _calendar_unit(period.start, end))
    rel = period.relative
    tomorrow = today + timedelta(days=1)
    if rel == "today":
        return Window(today, tomorrow, "day")
    if rel == "yesterday":
        return Window(today - timedelta(days=1), today, "day")
    monday = today - timedelta(days=today.weekday())
    if rel == "this_week":
        return Window(monday, monday + timedelta(days=7), "week")
    if rel == "last_week":
        return Window(monday - timedelta(days=7), monday, "week")
    if rel == "this_month":
        return Window(_month_start(today), _month_start(today, -1), "month")
    if rel == "last_month":
        return Window(_month_start(today, 1), _month_start(today), "month")
    quarter = date(today.year, (today.month - 1) // 3 * 3 + 1, 1)
    if rel == "this_quarter":
        return Window(quarter, _add_months(quarter, 3), "quarter")
    if rel == "last_quarter":
        return Window(_add_months(quarter, -3), quarter, "quarter")
    if rel == "this_year":
        return Window(date(today.year, 1, 1), date(today.year + 1, 1, 1), "year")
    if rel == "last_year":
        return Window(date(today.year - 1, 1, 1), date(today.year, 1, 1), "year")
    days = {"last_7_days": 7, "last_30_days": 30, "last_90_days": 90}.get(rel or "")
    if days:
        return Window(tomorrow - timedelta(days=days), tomorrow)
    if rel == "last_12_months":
        return Window(_month_start(today, 11), _month_start(today, -1))
    raise ValueError(f"unknown period {rel}")


def previous(window: Window, compare_to: str) -> Window:
    """The window *compare_to* compares *window* with."""
    if compare_to == "previous_year":
        return Window(_add_months(window.start, -12), _add_months(window.end, -12), window.unit)
    if window.unit in ("month", "quarter", "year"):
        months = {"month": 1, "quarter": 3, "year": 12}[window.unit]
        return Window(
            _add_months(window.start, -months), _add_months(window.end, -months), window.unit
        )
    length = window.end - window.start
    return Window(window.start - length, window.start, window.unit)
