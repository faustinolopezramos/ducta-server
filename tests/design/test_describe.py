"""Each declarative step said in one plain sentence."""

from __future__ import annotations

from ducta_server.design.describe import describe_stages

CASES = {
    "filter": [{"filter": ["status = 'paid'", "amount > 40"]}],
    "join": [
        {
            "join": {
                "with": "customers",
                "on": {"customer_id": "id"},
                "how": "left",
                "columns": {"region": "customer_region"},
            }
        }
    ],
    "aggregate": [
        {
            "aggregate": {
                "by": ["customer_id"],
                "measures": {"total": "sum(amount)", "n": "count(*)"},
            }
        }
    ],
}


def test_sentences_say_each_step():
    said = describe_stages(CASES["join"] + CASES["aggregate"] + CASES["filter"])
    assert said[0].startswith("Match each row with customers by customer_id with id")
    assert said[1] == "Summarise per customer_id: total = sum(amount) and n = count(*)."
    assert said[2] == "Keep the rows where status = 'paid' and amount > 40."
