"""
``ducta-server new`` drafts an intent (option A, 2026-11-20): the model writes the
intent, never code; Ducta checks it without a model.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

from ducta_server.intent.draft import (
    draft_intent,
    first_message,
    input_columns,
    next_step,
    spec_scope,
)
from ducta_server.intent.spec import load_intent, project_problems

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ai"))
from test_builder import FakeProvider  # noqa: E402

GOOD = """\
```yaml file=intents/store_totals.intent.yaml
intent: 1
want: >
  Paid amount per store. Cancelled orders do not count.
from: [raw_sales]
produces: gold.sales.store_totals
grain: [store_id]
columns:
  store_id: {type: string, not_null: true}
  amount:   {type: double, min: 0, tolerance: 0.01}
examples:
  - name: cancelled orders do not count
    given:
      raw_sales:
        - {order_id: a, store_id: s1, amount: 10.0, status: paid}
        - {order_id: b, store_id: s1, amount: 5.0, status: cancelled}
    expect:
      - {store_id: s1, amount: 10.0}
```
```yaml catalog
gold.sales.store_totals:
  description: Paid amount per store
```
"""

#: `price` is not a column of raw_sales.
WRONG_COLUMN = GOOD.replace("amount: 10.0, status: paid", "price: 10.0, status: paid")


def test_the_model_is_told_the_inputs_real_columns_and_the_names_taken(project: Path):
    assert input_columns(project, "raw_sales") == {
        "order_id": "string",
        "store_id": "string",
        "ts": "string",
        "amount": "double",
        "status": "string",
    }
    message = first_message(project, "paid amount per store")
    assert "- raw_sales (source data)" in message
    assert "columns: order_id string, store_id string" in message
    assert "daily_store_sales" in message.split("# Names already taken")[1]


def test_a_drafted_intent_writes_the_intent_and_its_new_output_only(project: Path):
    draft = draft_intent(project, "paid amount per store", FakeProvider(GOOD))
    assert draft.ok, draft.blocking
    assert draft.kind == "intent_spec" and draft.target == "store_totals"
    intent_text = draft.files["intents/store_totals.intent.yaml"]
    assert intent_text.startswith("# Drafted by `ducta-server new` from: paid amount per store")
    assert "check every row" in intent_text
    catalog_rel = next(r for r in draft.files if r.startswith("catalog/"))
    entry = yaml.safe_load(draft.files[catalog_rel])["gold.sales.store_totals"]
    assert entry == {"format": "parquet", "description": "Paid amount per store"}
    assert draft.new_datasets == ["gold.sales.store_totals"]
    assert "ducta-server compile store_totals" in next_step(draft)


def test_an_example_with_a_column_the_input_lacks_goes_back_to_the_model(project: Path):
    provider = FakeProvider(WRONG_COLUMN, GOOD)
    draft = draft_intent(project, "paid amount per store", provider)
    assert draft.ok and len(draft.attempts) == 2
    feedback = provider.calls[1][-1].content
    assert "price is not a column of raw_sales" in feedback


#: Two expected rows for store s1, though the grain says one row per store.
TWO_ROWS_ONE_GRAIN = GOOD.replace(
    "      - {store_id: s1, amount: 10.0}\n",
    "      - {store_id: s1, amount: 10.0}\n      - {store_id: s1, amount: 5.0}\n",
)


def test_expected_rows_that_repeat_the_grain_go_back_to_the_model(project: Path):
    provider = FakeProvider(TWO_ROWS_ONE_GRAIN, GOOD)
    draft = draft_intent(project, "paid amount per store", provider)
    assert draft.ok and len(draft.attempts) == 2
    feedback = provider.calls[1][-1].content
    assert "two expected rows have the same store_id (s1)" in feedback


def _intent(want: str, grain, columns):
    from ducta_server.intent.spec import parse_intent

    intent, problems = parse_intent("x", {
        "intent": 1, "want": want, "from": ["raw_sales"], "produces": "gold.sales.x",
        "grain": grain, "columns": columns,
        "examples": [{"name": "one", "given": {"raw_sales": [{"a": 1}]}, "expect": []}],
    })  # fmt: skip
    assert intent is not None, problems
    return intent


def test_a_want_that_repeats_the_template_goes_back():
    from ducta_server.intent.draft import _want_problems

    copied = _intent("What one row is, which rows count, and every rule of the request in words.",
                     ["store_id"], {"store_id": {"type": "string"}})  # fmt: skip
    assert _want_problems(copied) and "repeats the template" in _want_problems(copied)[0]
    own = _intent("One row per store: the paid amount of its orders.", ["store_id"],
                  {"store_id": {"type": "string"}})  # fmt: skip
    assert _want_problems(own) == []


def test_a_request_per_month_needs_a_month_in_the_grain_not_a_date():
    from ducta_server.intent.draft import _period_problems

    by_day = _intent("Orders per category and month.", ["category", "order_date"],
                     {"category": {"type": "string"}, "order_date": {"type": "date"}})  # fmt: skip
    problems = _period_problems("Orders per category and month", by_day)
    assert problems and "one row per month" in problems[0] and "order_date" in problems[0]
    assert "per day" not in problems[0]
    by_month = _intent("Orders per category and month.", ["category", "month"],
                       {"category": {"type": "string"}, "month": {"type": "string"}})  # fmt: skip
    assert _period_problems("Orders per category and month", by_month) == []
    # A daily request keeps its date.
    assert _period_problems("Orders per category and day", by_day) == []
    assert _period_problems("Orders per category", by_day) == []
    assert _period_problems("Orders per category, from the monthly file", by_day) == []
    assert _period_problems("Monthly orders per category", by_day)
    # The feedback appended after the request does not change what the person asked.
    again = "Orders per category and month\n\nA check asked for this:\n- " + problems[0]
    assert _period_problems(again, by_day) == problems


def test_an_output_another_pipeline_writes_is_refused_with_a_free_name_to_use():
    from ducta_server.intent.draft import free_output

    catalog = {"silver.etl.clean_data", "gold.etl.orders_by_month"}
    assert (
        free_output("silver.etl.clean_data", "orders_by_category", catalog)
        == "gold.etl.orders_by_category"
    )
    assert (
        free_output("silver.etl.clean_data", "orders_by_month", catalog)
        == "gold.etl.orders_by_month_2"
    )
    assert free_output("clean_data", "x", catalog) == "gold.analytics.x"


def test_an_output_already_written_gets_a_free_name(project: Path):
    (project / "pipelines" / "other.yaml").write_text(
        "nodes:\n  w:\n    run: src.o:w\n    inputs: {s: raw_sales}\n"
        "    outputs: [gold.sales.store_totals]\n"
    )
    catalog = next((project / "catalog").glob("*.yaml"))
    catalog.write_text(catalog.read_text() + "\ngold.sales.store_totals: {format: parquet}\n")
    taken = GOOD.replace(
        "```yaml catalog\ngold.sales.store_totals:\n  description: Paid amount per store\n```\n", ""
    )
    draft = draft_intent(project, "paid amount per store", FakeProvider(taken), max_attempts=1)
    assert draft.ok, draft.blocking
    # A name nobody writes, with its catalog entry, and no second call to the model.
    assert "produces: gold.sales.store_totals_2" in draft.files["intents/store_totals.intent.yaml"]
    assert draft.new_datasets == ["gold.sales.store_totals_2"]


def test_an_output_name_that_is_not_one_is_made_one(project: Path):
    odd = GOOD.replace("gold.sales.store_totals", "gold.sales.daily.store_totals")
    draft = draft_intent(project, "paid amount per store", FakeProvider(odd), max_attempts=1)
    assert draft.ok, draft.blocking
    assert draft.new_datasets == ["gold.sales.store_totals"]


def test_the_model_is_told_each_example_stands_alone_and_shows_each_condition():
    from ducta_server.intent.draft import SPEC_PROMPT

    assert "from THAT example's `given` rows only" in SPEC_PROMPT
    assert 'for "without duplicates"' in SPEC_PROMPT


def test_a_taken_name_is_changed_and_code_is_refused(project: Path):
    taken = GOOD.replace("store_totals.intent.yaml", "daily_store_sales.intent.yaml")
    with_code = GOOD + "```python file=pipelines/store_totals.py\ndef f():\n    pass\n```\n"
    renamed = draft_intent(project, "x", FakeProvider(taken), max_attempts=1)
    assert renamed.ok and renamed.target == "daily_store_sales_2"
    draft = draft_intent(project, "x", FakeProvider(with_code), max_attempts=1)
    assert not draft.ok
    messages = [m for a in draft.attempts for m in a.messages]
    assert any("leave out pipelines/store_totals.py" in m for m in messages)


def test_the_catalog_block_gives_the_new_output_a_description_only(project: Path):
    located = GOOD.replace(
        "  description: Paid amount per store\n",
        "  description: Paid amount per store\n  path: /tmp/elsewhere\n",
    )
    draft = draft_intent(project, "x", FakeProvider(located), max_attempts=1)
    assert draft.ok, draft.blocking
    catalog_rel = next(r for r in draft.files if r.startswith("catalog/"))
    assert "/tmp/elsewhere" not in draft.files[catalog_rel]  # where it lives is not the model's


def test_applied_it_is_an_intent_ready_to_compile(project: Path):
    from ducta_server.ai.apply import apply_draft

    draft = draft_intent(project, "paid amount per store", FakeProvider(GOOD))
    scope = spec_scope(project, draft)
    assert scope.editable == set(draft.files)
    apply_draft(project, draft)
    intent, problems, _ = load_intent(project, "store_totals")
    assert intent is not None, problems
    assert project_problems(project, intent) == []


def test_a_revision_keeps_the_kind_and_names_the_intent(project: Path):
    from ducta_server.ai.revise import revise

    draft = draft_intent(project, "paid amount per store", FakeProvider(GOOD))
    renamed = GOOD.replace("store_totals", "store_paid")
    revised = revise(project, draft, "call it store_paid", FakeProvider(renamed))
    assert revised.ok, revised.blocking
    assert revised.kind == "intent_spec" and revised.target == "store_paid"


def test_the_project_defaults_give_the_new_output_its_format(project: Path):
    config = project / "ducta.yaml"
    config.write_text(config.read_text() + 'defaults:\n  catalog:\n    "gold.*": {format: delta}\n')
    draft = draft_intent(project, "paid amount per store", FakeProvider(GOOD))
    catalog_rel = next(r for r in draft.files if r.startswith("catalog/"))
    entry = yaml.safe_load(draft.files[catalog_rel])["gold.sales.store_totals"]
    assert entry == {"description": "Paid amount per store"}  # delta, from the defaults
