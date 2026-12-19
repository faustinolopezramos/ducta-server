"""The pipeline made by code: what the examples and the words settle, what is said as an
assumption, and when it gives up and leaves the recipe to a model."""

from __future__ import annotations

import pytest
import yaml

from ducta_server.agents import engine_access
from ducta_server.agents.evals import GOALS
from ducta_server.agents.skeleton import Recipe, corrected, plan_of, solve, steps_of
from ducta_server.intent.spec import parse_intent
from ducta_server.intent.verify import verify_plan

pytest.importorskip("duckdb")


def intent_of(text: str, name: str = "x"):
    intent, problems = parse_intent(name, yaml.safe_load(text))
    assert intent is not None, problems
    return intent


SALES = """\
intent: 1
want: {want}
from: [sales]
produces: gold.shop.x
grain: [{grain}]
columns: {columns}
examples:
  - name: one
    given:
      sales:
{given}
    expect:
{expect}
"""


def sales(want, grain, columns, given, expect):
    return intent_of(SALES.format(
        want=want, grain=grain, columns=columns,
        given="\n".join(f"        - {g}" for g in given),
        expect="\n".join(f"      - {e}" for e in expect)))  # fmt: skip


@pytest.mark.parametrize("goal", GOALS, ids=lambda g: g.id)
def test_the_everyday_requests_need_no_model(goal):
    intent = intent_of(goal.intent, goal.id.replace("-", "_"))
    found = solve(intent, goal.request)
    assert found is not None
    plan = plan_of(found.recipe, intent, nodes=set(), pipelines=set(), datasets=set())
    assert verify_plan(intent, engine_access.all_nodes(plan)).ok


def test_spanish_words_and_other_column_names():
    intent = sales(
        "Una fila por tienda y mes con la suma de ventas, sin registros duplicados ni anulados.",
        "tienda, mes", "{tienda: {type: string}, mes: {type: string}, ventas: {type: double}}",
        ["{ticket_id: 1, tienda: A, estado: ok, importe: 5.0, fecha: '2025-03-01'}",
         "{ticket_id: 1, tienda: A, estado: ok, importe: 5.0, fecha: '2025-03-01'}",
         "{ticket_id: 2, tienda: A, estado: ok, importe: 7.0, fecha: '2025-03-09'}",
         "{ticket_id: 3, tienda: B, estado: ok, importe: 1.0, fecha: '2025-04-09'}"],
        ["{tienda: A, mes: '2025-03', ventas: 12.0}", "{tienda: B, mes: '2025-04', ventas: 1.0}"],
    )  # fmt: skip
    recipe = solve(intent, "").recipe
    assert recipe.unique and recipe.measures == {"ventas": "sum(importe)"}
    assert recipe.derive == {"mes": "substr(cast(fecha as text), 1, 7)"}


def test_a_value_the_words_leave_out_is_left_out():
    intent = sales(
        "Amount per store without cancelled sales.", "store",
        "{store: {type: string}, total_amount: {type: double}}",
        ["{store: A, status: paid, amount: 5.0}", "{store: A, status: cancelled, amount: 9.0}",
         "{store: A, status: pending, amount: 2.0}"],
        ["{store: A, total_amount: 7.0}"],
    )  # fmt: skip
    assert solve(intent, "").recipe.filters == ("status <> 'cancelled'",)


def test_what_the_examples_do_not_settle_is_said():
    intent = sales(
        "Amount per store without duplicates.", "store",
        "{store: {type: string}, total_amount: {type: double}}",
        ["{sale_id: 1, store: A, amount: 5.0}", "{sale_id: 2, store: A, amount: 2.0}"],
        ["{store: A, total_amount: 7.0}"],
    )  # fmt: skip
    found = solve(intent, "")
    assert found.recipe.unique  # the words ask for it
    assert "Repeated rows count once; no example has a repeated row." in found.assumptions


def test_the_names_decide_when_one_row_fits_every_aggregate():
    # With a single sale, sum, average, min and max are the same number.
    intent = sales(
        "Average amount per store.", "store",
        "{store: {type: string}, average_amount: {type: double}}",
        ["{store: A, amount: 5.0}"], ["{store: A, average_amount: 5.0}"],
    )  # fmt: skip
    assert solve(intent, "").recipe.measures == {"average_amount": "avg(amount)"}


def test_it_gives_up_on_what_it_cannot_say():
    running = sales(
        "The running total of each sale.", "sale_id",
        "{sale_id: {type: bigint}, running: {type: double}}",
        ["{sale_id: 1, amount: 5.0}", "{sale_id: 2, amount: 2.0}"],
        ["{sale_id: 1, running: 5.0}", "{sale_id: 2, running: 7.0}"],
    )  # fmt: skip
    assert solve(running, "") is None


def test_a_row_too_many_is_not_the_result():
    """The verifier accepts extra rows; here they say the recipe is not the one."""
    intent = sales(
        "Amount per store.", "store", "{store: {type: string}, total_amount: {type: double}}",
        ["{store: A, kind: x, amount: 5.0}", "{store: B, kind: y, amount: 2.0}"],
        ["{store: A, total_amount: 5.0}"],
    )  # fmt: skip
    assert solve(intent, "") is None


def test_the_plan_takes_names_nobody_has():
    intent = intent_of(GOALS[0].intent, "monthly")
    recipe = solve(intent, GOALS[0].request).recipe
    plan = plan_of(recipe, intent, nodes={"monthly", "monthly_rows"}, pipelines={"monthly"},
                   datasets={"silver.eval.monthly_rows"})  # fmt: skip
    ((pipeline, spec),) = plan["pipelines"].items()
    assert pipeline == "monthly_2" and set(spec["nodes"]) == {"monthly_2", "monthly_rows_2"}
    assert "silver.eval.monthly_rows_2" in plan["datasets"]


def test_a_models_recipe_is_read_or_refused_with_the_reason():
    ok = Recipe.from_dict(
        {"main": "o", "filters": "a > 1", "top": {"n": "2", "order_by": "x desc"}}
    )
    assert ok.filters == ("a > 1",) and ok.top == {"n": 2, "order_by": ["x desc"]}
    with pytest.raises(ValueError, match="unknown field.*steps"):
        Recipe.from_dict({"main": "o", "steps": []})
    with pytest.raises(ValueError, match="`joins` needs"):
        Recipe.from_dict({"main": "o", "joins": [{"with": "c"}]})
    intent = intent_of(GOALS[8].intent)
    steps = steps_of(Recipe("orders", measures={"total_amount": "sum(amount)"},
                            top={"n": 3, "order_by": ["total_amount desc"]}), intent)  # fmt: skip
    assert steps[-1] == {"select": ["customer_id", "total_amount"]}


def test_a_year_and_a_value_are_both_rules():
    intent = sales(
        "How many active employees were hired in 2024, per store.", "store",
        "{store: {type: string}, hired: {type: bigint}}",
        ["{employee_id: 1, store: IT, state: active, hired_on: '2024-03-01'}",
         "{employee_id: 2, store: IT, state: active, hired_on: '2023-03-01'}",
         "{employee_id: 3, store: IT, state: left, hired_on: '2024-03-01'}"],
        ["{store: IT, hired: 1}"],
    )  # fmt: skip
    recipe = solve(intent, "Employees hired per store in 2024, only active ones").recipe
    assert recipe.filters == ("state = 'active'", "substr(cast(hired_on as text), 1, 4) = '2024'")
    assert recipe.measures == {"hired": "count(*)"}


def test_a_number_nothing_uses_leaves_it_to_the_model():
    intent = sales(
        "Amount per store.", "store", "{store: {type: string}, total_amount: {type: double}}",
        ["{sale_id: 1, store: A, amount: 5.0}"], ["{store: A, total_amount: 5.0}"],
    )  # fmt: skip
    assert solve(intent, "Amount per store") is not None
    assert solve(intent, "Amount per store in stores with 12 or more sales") is None


def test_the_latest_row_of_each_key():
    intent = sales(
        "One row per client with the address of its most recent record.", "client_id",
        "{client_id: {type: bigint}, address: {type: string}}",
        ["{client_id: 1, address: Old 1, updated_at: '2025-01-01'}",
         "{client_id: 1, address: New 2, updated_at: '2025-03-01'}"],
        ["{client_id: 1, address: New 2}"],
    )  # fmt: skip
    recipe = solve(intent, "").recipe
    assert (recipe.unique, recipe.keep) == (("client_id",), ("updated_at desc",))


def test_two_ways_to_compute_it_are_said():
    intent = sales(
        "The price of each store.", "store", "{store: {type: string}, price: {type: double}}",
        ["{store: A, price: 5.0}"], ["{store: A, price: 5.0}"],
    )  # fmt: skip
    assert any("the examples fit" in a for a in solve(intent, "").assumptions)


TWO = """\
# kept
intent: 1
want: Orders and amount per category.
from: [orders]
produces: gold.shop.x
grain: [category]
columns: {category: {type: string}, number_of_orders: {type: bigint}, total_amount: {type: double}}
examples:
  - name: right
    given: {orders: [{order_id: 1, category: A, amount: 5.0}, {order_id: 2, category: A, amount: 2.0}]}
    expect: [{category: A, number_of_orders: 2, total_amount: 7.0}]
  - name: wrong
    given: {orders: [{order_id: 3, category: A, amount: 4.0}, {order_id: 4, category: B, amount: 1.0}]}
    expect: [{category: A, number_of_orders: 2, total_amount: 9.0}, {category: B, number_of_orders: 1, total_amount: 1.0}]
rules: {row_count: {min: 1}}
"""


def test_a_drafts_sums_are_done_by_code_and_said(tmp_path):
    from ducta_server.agents.base import Context
    from ducta_server.agents.specialists import _with_right_sums

    assert solve(intent_of(TWO), "") is None
    context = Context(project_root=tmp_path, env="dev", goal_id="g", request="orders per category",
                      inputs={}, feedback=[])  # fmt: skip
    text, notes = _with_right_sums(TWO, "intents/x.intent.yaml", context)
    assert notes == [
        "Example 'wrong': number_of_orders of A is 1, not 2",
        "Example 'wrong': total_amount of A is 4.0, not 9.0",
    ]
    assert text.startswith("# kept") and "row_count" in text
    assert solve(intent_of(text), "") is not None


def test_a_rule_the_code_does_not_know_is_not_corrected_away():
    # 'wrong' leaves out a whole group: that is a rule, not a sum.
    intent = intent_of(TWO.replace(", {category: B, number_of_orders: 1, total_amount: 1.0}]", "]"))
    assert corrected(intent, "") == ({}, [])


def test_a_month_written_as_a_date_and_an_input_nobody_needs():
    intent = intent_of("""\
intent: 1
want: Orders each month.
from: [orders, customers]
produces: gold.shop.x
grain: [month]
columns: {month: {type: date}, order_count: {type: bigint}}
examples:
  - name: one
    given:
      orders: [{order_id: 1, customer_id: a, order_date: "2023-01-15"}]
      customers: [{customer_id: a, country: USA}]
    expect: [{month: "2023-01-01", order_count: 1}]
""")
    recipe = solve(intent, "").recipe
    assert recipe.joins == () and "date_trunc" in recipe.derive["month"]


def test_a_group_with_no_row_that_counts_is_not_in_the_result():
    intent = intent_of("""\
intent: 1
want: Total amount per customer, only paid orders.
from: [orders]
produces: gold.shop.x
grain: [customer_id]
columns: {customer_id: {type: string}, total_amount: {type: double}}
examples:
  - name: one
    given:
      orders:
        - {order_id: 1, customer_id: a, status: paid, amount: 5.0}
        - {order_id: 2, customer_id: b, status: pending, amount: 7.0}
    expect: [{customer_id: a, total_amount: 5.0}, {customer_id: b, total_amount: 0.0}]
""")
    fixes, notes = corrected(intent, "")
    assert fixes == {"one": [{"customer_id": "a", "total_amount": 5.0}]}
    assert notes == ["Example 'one': no row counts for b, so it is not in the result"]


def test_one_example_with_a_slip_is_corrected_by_what_the_words_ask():
    intent = intent_of("""\
intent: 1
want: The 2 customers with the highest total amount.
from: [orders]
produces: gold.shop.x
grain: [customer_id]
columns: {customer_id: {type: string}, total_amount: {type: double}}
examples:
  - name: one
    given:
      orders:
        - {order_id: 1, customer_id: a, amount: 100.0}
        - {order_id: 2, customer_id: a, amount: 50.0}
        - {order_id: 3, customer_id: b, amount: 90.0}
        - {order_id: 4, customer_id: c, amount: 10.0}
    expect: [{customer_id: a, total_amount: 200.0}, {customer_id: b, total_amount: 90.0}]
""")
    fixes, notes = corrected(intent, "The 2 customers with the highest total amount")
    assert fixes["one"][0] == {"customer_id": "a", "total_amount": 150.0}
    assert notes == ["Example 'one': total_amount of a is 150.0, not 200.0"]


def test_an_example_that_contradicts_the_words_goes_back_with_the_right_rows(tmp_path):
    from ducta_server.agents.base import Context
    from ducta_server.agents.specialists import _unfollowed

    text = """\
intent: 1
want: Number of orders each month.
from: [orders]
produces: gold.shop.x
grain: [month]
columns: {month: {type: date}, order_count: {type: bigint}}
examples:
  - name: one
    given: {orders: [{order_id: 1, order_date: "2023-01-01"}, {order_id: 2, order_date: "2023-01-02"}]}
    expect: [{month: "2023-01-01", order_count: 1}, {month: "2023-01-02", order_count: 1}]
"""
    context = Context(project_root=tmp_path, env="dev", goal_id="g", request="orders per month",
                      inputs={}, feedback=[])  # fmt: skip
    (said,) = _unfollowed(text, "intents/x.intent.yaml", context)
    assert "order_count should be 1 and is 2" in said and "no row for month=2023-01-02" in said


def test_a_figure_that_fits_by_coincidence_is_not_taken():
    intent = sales(
        "Number of customers per store.", "store",
        "{store: {type: string}, customer_count: {type: bigint}}",
        ["{customer_id: a, store: A, quantity: 7}", "{customer_id: b, store: A, quantity: 3}"],
        ["{store: A, customer_count: 7}"],
    )  # fmt: skip
    assert solve(intent, "") is None


def test_a_month_kept_under_the_name_of_the_date():
    intent = intent_of("""\
intent: 1
want: Total quantity sold per month, excluding cancelled orders.
from: [orders]
produces: gold.shop.x
grain: [order_date]
columns: {order_date: {type: date}, total_quantity: {type: bigint}}
examples:
  - name: one
    given:
      orders:
        - {order_id: 1, status: completed, quantity: 10, order_date: "2023-01-15"}
        - {order_id: 2, status: cancelled, quantity: 5, order_date: "2023-01-20"}
        - {order_id: 3, status: completed, quantity: 15, order_date: "2023-01-25"}
    expect: [{order_date: "2023-01-01", total_quantity: 25}]
""")
    recipe = solve(intent, "").recipe
    assert "date_trunc('month'" in recipe.derive["order_date"]
    assert recipe.measures == {"total_quantity": "sum(quantity)"} and recipe.unique == ()


def test_repeated_rows_are_dropped_only_when_the_words_ask_for_it():
    from ducta_server.agents.skeleton import unasked_duplicates

    steps = [{"deduplicate": {"keys": ["order_date"]}}, {"filter": ["amount > 0"]}]
    assert unasked_duplicates(steps, "Quantity per month") == steps[1:]
    assert unasked_duplicates(steps, "Orders per month, without duplicates") == steps
    assert unasked_duplicates(steps, "The latest address of each client") == steps


def test_an_input_whose_dataset_has_a_dotted_name():
    """An uploaded file is ``sources.<name>``: examples name the dataset, steps the parameter."""
    intent = intent_of("""\
intent: 1
want: Total amount per category, without cancelled orders.
from: [sources.orders]
produces: gold.shop.x
grain: [category]
columns: {category: {type: string}, total_amount: {type: double}}
examples:
  - name: one
    given:
      sources.orders:
        - {category: A, amount: 5.0, status: paid}
        - {category: A, amount: 2.0, status: cancelled}
        - {category: B, amount: 1.0, status: paid}
    expect:
      - {category: A, total_amount: 5.0}
      - {category: B, total_amount: 1.0}
""")
    found = solve(intent, "")
    assert found is not None and found.recipe.main == "orders"
    plan = plan_of(found.recipe, intent, nodes=set(), pipelines=set(), datasets=set())
    assert verify_plan(intent, engine_access.all_nodes(plan)).ok
