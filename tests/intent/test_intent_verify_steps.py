"""Declarative steps proved against an intent's examples and column rules."""

from __future__ import annotations

import ducta
import pytest

from ducta_server.intent.spec import parse_intent
from ducta_server.intent.verify import verify_plan

pytest.importorskip("duckdb")

INTENT = {
    "intent": 1,
    "want": "Net sales per store and day",
    "from": ["sales", "returns"],
    "produces": "gold.sales.daily",
    "grain": ["store_id", "day"],
    "columns": {"store_id": {"type": "string", "not_null": True}, "day": {"type": "string"},
                "net": {"type": "double", "min": 0, "tolerance": 0.01}},
    "examples": [{
        "name": "a return subtracts from its day",
        "given": {"sales": [{"store_id": "s1", "day": "2026-01-01", "amount": 100.0},
                            {"store_id": "s1", "day": "2026-01-01", "amount": 20.0}],
                  "returns": [{"store_id": "s1", "day": "2026-01-01", "refund": 40.0}]},
        "expect": [{"store_id": "s1", "day": "2026-01-01", "net": 80.0}],
    }],
}  # fmt: skip

GOOD = [
    {"aggregate": {"by": ["store_id", "day"], "measures": {"gross": "sum(amount)"}}},
    {"join": {"with": "returns", "on": ["store_id", "day"], "how": "left", "columns": ["refund"]}},
    {"derive": {"net": "gross - coalesce(refund, 0)"}},
    {"select": ["store_id", "day", "net"]},
]


def _intent():
    intent, problems = parse_intent("daily", INTENT)
    assert intent is not None, problems
    return intent


def _one_node(steps):
    """*steps* as the one node of a plan that writes the intent's dataset."""
    node = {"inputs": {"sales": "sales", "returns": "returns"},
            "outputs": ["gold.sales.daily"], "steps": steps}  # fmt: skip
    return verify_plan(_intent(), {"daily": node})


def test_good_steps_pass_the_example():
    result = _one_node(GOOD)
    assert result.ok, result


def test_wrong_steps_fail_with_the_missing_row():
    wrong = GOOD[:2] + [{"derive": {"net": "gross"}}, {"select": ["store_id", "day", "net"]}]
    result = _one_node(wrong)
    assert not result.ok and result.examples[0].missing == [
        {"store_id": "s1", "day": "2026-01-01", "net": 80.0}
    ]


def test_column_rules_hold_on_the_output():
    negative = GOOD[:2] + [
        {"derive": {"net": "coalesce(refund, 0) - gross"}},
        {"select": ["store_id", "day", "net"]},
    ]
    result = _one_node(negative)
    assert not result.ok and "below 0" in result.examples[0].problem


def test_a_plan_of_nodes_is_proved_end_to_end():
    plan = {
        "daily_gross": {"inputs": {"sales": "sales"}, "outputs": ["silver.sales.gross"],
                        "steps": [GOOD[0]]},
        "daily_net": {"inputs": {"gross": "silver.sales.gross", "returns": "returns"},
                      "outputs": ["gold.sales.daily"], "steps": GOOD[1:]},
    }  # fmt: skip
    assert verify_plan(_intent(), plan).ok
    broken = {"x": {"inputs": {"a": "nowhere"}, "outputs": ["gold.sales.daily"], "steps": []}}
    assert "nothing writes" in verify_plan(_intent(), broken).static_errors[0]
