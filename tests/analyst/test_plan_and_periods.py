"""The plan's schema and the dates computed from it (never by a model)."""

from __future__ import annotations

from datetime import date

import pytest

from ducta_server.analyst import periods
from ducta_server.analyst.plan import MAX_ROWS, InvalidPlan, Period, parse_plan


@pytest.mark.parametrize(
    ("relative", "start", "last", "label"),
    [
        ("this_month", date(2026, 11, 1), date(2026, 11, 30), "November 2026"),
        ("last_month", date(2026, 10, 1), date(2026, 10, 31), "October 2026"),
        ("this_quarter", date(2026, 10, 1), date(2026, 12, 31), "Q4 2026"),
        ("last_quarter", date(2026, 7, 1), date(2026, 9, 30), "Q3 2026"),
        ("this_year", date(2026, 1, 1), date(2026, 12, 31), "2026"),
        ("last_year", date(2025, 1, 1), date(2025, 12, 31), "2025"),
        ("today", date(2026, 11, 15), date(2026, 11, 15), "2026-11-15"),
        ("this_week", date(2026, 11, 9), date(2026, 11, 15), "2026-11-09 to 2026-11-15"),
        ("last_7_days", date(2026, 11, 9), date(2026, 11, 15), "2026-11-09 to 2026-11-15"),
        ("last_12_months", date(2025, 12, 1), date(2026, 11, 30), "2025-12-01 to 2026-11-30"),
    ],
)
def test_relative_periods_are_calendar_days(relative, start, last, label):
    window = periods.resolve(Period(relative=relative), date(2026, 11, 15))
    assert (window.start, window.last_day, window.label) == (start, last, label)


def test_january_looks_back_into_last_year():
    window = periods.resolve(Period(relative="last_month"), date(2027, 1, 10))
    assert (window.start, window.last_day) == (date(2026, 12, 1), date(2026, 12, 31))


def test_previous_period_and_previous_year():
    november = periods.resolve(Period(relative="this_month"), date(2026, 11, 15))
    assert periods.previous(november, "previous_period").label == "October 2026"
    assert periods.previous(november, "previous_year").label == "November 2025"
    days = periods.resolve(
        Period(start=date(2026, 3, 1), end=date(2026, 3, 10)), date(2026, 11, 15)
    )
    before = periods.previous(days, "previous_period")
    assert (before.start, before.last_day) == (date(2026, 2, 19), date(2026, 2, 28))
    leap = periods.resolve(Period(start=date(2028, 2, 29), end=date(2028, 2, 29)), date(2028, 3, 1))
    assert periods.previous(leap, "previous_year").start == date(2027, 2, 28)


def test_explicit_dates_that_cover_a_calendar_unit_compare_as_that_unit():
    today = date(2026, 11, 15)
    june = periods.resolve(Period(start=date(2025, 6, 1), end=date(2025, 6, 30)), today)
    assert june.label == "June 2025"
    assert periods.previous(june, "previous_period").label == "May 2025"
    q = periods.resolve(Period(start=date(2025, 4, 1), end=date(2025, 6, 30)), today)
    assert periods.previous(q, "previous_period").label == "Q1 2025"
    odd = periods.resolve(Period(start=date(2025, 6, 2), end=date(2025, 6, 30)), today)
    assert odd.unit is None


def test_all_time_has_no_window():
    assert periods.resolve(Period(relative="all_time"), date(2026, 1, 1)) is None
    assert periods.resolve(None, date(2026, 1, 1)) is None


def test_a_plan_is_strict():
    plan = parse_plan({"intent": "ranking", "metrics": ["Ingresos"], "dimensions": ["Producto"]})
    assert plan.row_limit() == 10
    assert parse_plan({"intent": "trend", "metrics": ["Ingresos"]}).grain == "month"
    assert parse_plan({"intent": "value", "metrics": ["x"], "limit": 5}).row_limit() == 5
    bad = [
        {"intent": "value", "metrics": ["x"], "sql": "DROP TABLE t0"},  # no SQL from anyone
        {"intent": "ranking", "metrics": ["x"]},  # nothing to rank by
        {"intent": "compare", "metrics": ["x"], "period": {"relative": "this_month"}},
        {"intent": "value", "metrics": ["x"], "compare_to": "previous_period"},
        {"intent": "value", "metrics": []},
        {"intent": "value", "metrics": ["x"], "limit": MAX_ROWS + 1},
        {"intent": "value", "metrics": ["x"], "period": {"relative": "next_century"}},
        {
            "intent": "value",
            "metrics": ["x"],
            "filters": [{"column": "a", "op": "LIKE", "value": "%"}],
        },
        {
            "intent": "value",
            "metrics": ["x"],
            "period": {"start": "2026-02-01", "end": "2026-01-01"},
        },
    ]
    for data in bad:
        with pytest.raises(InvalidPlan):
            parse_plan(data)
