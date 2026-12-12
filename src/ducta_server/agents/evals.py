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

Ten everyday requests carried through the agents' journey, to measure how many end in
the right result: ``ducta-server eval --suite build`` (from the words) and ``--suite
steps`` (from an intent a person would have approved, so only the design, the steps and
the run are measured).

Every case builds on a fresh copy of Ducta's template project with three small sources
made here (nothing of yours is read). Each gate is approved by code, the pipelines really
run (pandas engine), and the case passes only when the dataset written holds the rows a
reference SQL query gives. Column names may differ: a request does not fix them.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

PERSON = {"id": "eval", "username": "eval", "permissions": ["*"]}


@dataclass(frozen=True)
class BuildGoal:
    """One request, the intent a person would approve for it, and what is right."""

    id: str
    request: str
    #: DuckDB SQL over ``orders``, ``raw_orders``, ``customers`` and ``products``.
    reference: str
    intent: str
    about: str = ""


# ── the sources ─────────────────────────────────────────────────────────────


def _orders() -> List[Tuple[Any, ...]]:
    rows = []
    for i in range(1, 61):
        quantity = 1 + (i * 7) % 4
        price = 5.0 + (i * 13) % 37
        rows.append(
            (
                i,
                f"c{1 + (i * 5) % 8}",
                f"p{1 + (i * 3) % 6}",
                ("paid", "paid", "paid", "cancelled", "pending")[i % 5],
                quantity,
                price,
                quantity * price,
                f"2025-{1 + i % 3:02d}-{1 + (i * 11) % 9:02d}",
            )
        )
    return rows


def sources() -> Dict[str, str]:
    """The files a case adds to the template: three sources, and one with repeats."""
    head = "order_id,customer_id,product_id,status,quantity,unit_price,amount,order_date"
    lines = [",".join(str(v) for v in r) for r in _orders()]
    customers = "customer_id,country\n" + "".join(
        f"c{i},{('Chile', 'Peru', 'Mexico')[i % 3]}\n" for i in range(1, 9)
    )
    products = "product_id,category\n" + "".join(
        f"p{i},{('toys', 'books')[i % 2]}\n" for i in range(1, 7)
    )
    entry = (
        "{name}:\n  description: {about}\n  format: csv\n  path: data/{name}.csv\n"
        "  options: {{header: true, inferSchema: true}}\n"
    )
    catalog = "".join(
        entry.format(name=name, about=about)
        for name, about in (
            ("orders", "Orders, one row each"),
            ("raw_orders", "Orders as received, some of them repeated"),
            ("customers", "Customers and their country"),
            ("products", "Products and their category"),
        )
    )
    return {
        "data/orders.csv": "\n".join([head, *lines]) + "\n",
        "data/raw_orders.csv": "\n".join([head, *lines, *lines[::4]]) + "\n",
        "data/customers.csv": customers,
        "data/products.csv": products,
        "catalog.yaml": catalog,
    }


# ── the requests ────────────────────────────────────────────────────────────

_O = '{{order_id: {0}, customer_id: {1}, product_id: {2}, status: {3}, quantity: {4}, unit_price: {5}, amount: {6}, order_date: "{7}"}}'


def _rows(*rows: Sequence[Any]) -> str:
    return "\n".join("        - " + _O.format(*r) for r in rows)


def _intent(name: str, want: str, inputs: str, grain: str, columns: str, examples: str) -> str:
    return (
        f"intent: 1\nwant: {want}\nfrom: [{inputs}]\nproduces: gold.eval.{name}\n"
        f"grain: [{grain}]\ncolumns:\n{columns}examples:\n{examples}"
    )


def _example(name: str, given: Dict[str, str], expect: str) -> str:
    sources_text = "".join(f"      {k}:\n{v}\n" for k, v in given.items())
    return f"  - name: {name}\n    given:\n{sources_text}    expect:\n{expect}"


_A = (1, "c1", "p1", "paid", 2, 10.0, 20.0, "2025-01-02")
_B = (2, "c1", "p2", "paid", 1, 30.0, 30.0, "2025-01-20")
_C = (3, "c2", "p1", "cancelled", 3, 10.0, 30.0, "2025-02-03")
_D = (4, "c3", "p3", "paid", 2, 60.0, 120.0, "2025-02-03")

GOALS: List[BuildGoal] = [
    BuildGoal(
        "monthly-unique",
        "Number of orders and total amount per month, from raw_orders, without duplicate orders",
        "SELECT substr(CAST(order_date AS VARCHAR), 1, 7), count(*), sum(amount) "
        "FROM (SELECT DISTINCT * FROM raw_orders) GROUP BY 1",
        _intent(
            "monthly_unique",
            "One row per month with its orders and amount; a repeated order counts once.",
            "raw_orders",
            "month",
            "  month: {type: string, not_null: true}\n  order_count: {type: bigint, min: 1}\n"
            "  total_amount: {type: double, tolerance: 0.01}\n",
            _example(
                "a repeated order counts once",
                {"raw_orders": _rows(_A, _A, _B, _C)},
                "      - {month: '2025-01', order_count: 2, total_amount: 50.0}\n"
                "      - {month: '2025-02', order_count: 1, total_amount: 30.0}\n",
            ),
        ),
        about="group by month, repeated orders counted once",
    ),
    BuildGoal(
        "amount-per-category",
        "Total amount per product category, from orders and products",
        "SELECT category, sum(amount) FROM orders JOIN products USING (product_id) GROUP BY 1",
        _intent(
            "amount_per_category",
            "One row per product category with the total amount of its orders.",
            "orders, products",
            "category",
            "  category: {type: string}\n  total_amount: {type: double, tolerance: 0.01}\n",
            _example(
                "each order takes its product's category",
                {
                    "orders": _rows(_A, _B, _C),
                    "products": "        - {product_id: p1, category: toys}\n"
                    "        - {product_id: p2, category: books}",
                },
                "      - {category: toys, total_amount: 50.0}\n"
                "      - {category: books, total_amount: 30.0}\n",
            ),
        ),
        about="a dimension joined, then grouped",
    ),
    BuildGoal(
        "unique-orders",
        "One row per order from raw_orders, without duplicates, with order_id, customer_id, "
        "amount and order_date",
        "SELECT DISTINCT order_id, customer_id, amount, CAST(order_date AS VARCHAR) "
        "FROM raw_orders",
        _intent(
            "unique_orders",
            "One row per order; a repeated order appears once.",
            "raw_orders",
            "order_id",
            "  order_id: {type: bigint, not_null: true}\n  customer_id: {type: string}\n"
            "  amount: {type: double}\n  order_date: {type: string}\n",
            _example(
                "a repeated order appears once",
                {"raw_orders": _rows(_A, _A, _B)},
                '      - {order_id: 1, customer_id: c1, amount: 20.0, order_date: "2025-01-02"}\n'
                '      - {order_id: 2, customer_id: c1, amount: 30.0, order_date: "2025-01-20"}\n',
            ),
        ),
        about="remove repeated rows, keep some columns",
    ),
    BuildGoal(
        "paid-per-customer",
        "Total amount per customer_id from orders, only the orders whose status is paid",
        "SELECT customer_id, sum(amount) FROM orders WHERE status = 'paid' GROUP BY 1",
        _intent(
            "paid_per_customer",
            "One row per customer with the total amount of its paid orders; others do not count.",
            "orders",
            "customer_id",
            "  customer_id: {type: string, not_null: true}\n"
            "  total_amount: {type: double, tolerance: 0.01}\n",
            _example(
                "only paid orders add up",
                {
                    "orders": _rows(
                        _A, _B, _D, (5, "c1", "p1", "pending", 1, 7.0, 7.0, "2025-02-04")
                    )
                },
                "      - {customer_id: c1, total_amount: 50.0}\n"
                "      - {customer_id: c3, total_amount: 120.0}\n",
            ),
        ),
        about="a filter by value, then grouped",
    ),
    BuildGoal(
        "amount-per-country",
        "Number of orders and total amount per country, from orders and customers",
        "SELECT country, count(*), sum(amount) FROM orders JOIN customers USING (customer_id) "
        "GROUP BY 1",
        _intent(
            "amount_per_country",
            "One row per country with the orders of its customers and their total amount.",
            "orders, customers",
            "country",
            "  country: {type: string}\n  order_count: {type: bigint, min: 1}\n"
            "  total_amount: {type: double, tolerance: 0.01}\n",
            _example(
                "each order takes its customer's country",
                {
                    "orders": _rows(_A, _B, _C),
                    "customers": "        - {customer_id: c1, country: Chile}\n"
                    "        - {customer_id: c2, country: Peru}",
                },
                "      - {country: Chile, order_count: 2, total_amount: 50.0}\n"
                "      - {country: Peru, order_count: 1, total_amount: 30.0}\n",
            ),
        ),
        about="a dimension joined, two measures",
    ),
    BuildGoal(
        "average-per-status",
        "Average amount of the orders per status, from orders",
        "SELECT status, avg(amount) FROM orders GROUP BY 1",
        _intent(
            "average_per_status",
            "One row per status with the average amount of its orders.",
            "orders",
            "status",
            "  status: {type: string, not_null: true}\n"
            "  average_amount: {type: double, tolerance: 0.01}\n",
            _example(
                "the average of each status",
                {"orders": _rows(_A, _B, _C)},
                "      - {status: paid, average_amount: 25.0}\n"
                "      - {status: cancelled, average_amount: 30.0}\n",
            ),
        ),
        about="an average per group",
    ),
    BuildGoal(
        "customers-per-month",
        "How many different customers bought each month, from orders",
        "SELECT substr(CAST(order_date AS VARCHAR), 1, 7), count(DISTINCT customer_id) "
        "FROM orders GROUP BY 1",
        _intent(
            "customers_per_month",
            "One row per month with how many different customers ordered in it.",
            "orders",
            "month",
            "  month: {type: string, not_null: true}\n  customers: {type: bigint, min: 1}\n",
            _example(
                "a customer with two orders counts once",
                {"orders": _rows(_A, _B, _C, _D)},
                "      - {month: '2025-01', customers: 1}\n"
                "      - {month: '2025-02', customers: 2}\n",
            ),
        ),
        about="distinct count per month",
    ),
    BuildGoal(
        "revenue-per-product",
        "Revenue per product_id from orders, where revenue is quantity times unit_price, "
        "only paid orders",
        "SELECT product_id, sum(quantity * unit_price) FROM orders WHERE status = 'paid' "
        "GROUP BY 1",
        _intent(
            "revenue_per_product",
            "One row per product with its revenue, quantity times unit_price, from paid orders.",
            "orders",
            "product_id",
            "  product_id: {type: string, not_null: true}\n"
            "  revenue: {type: double, tolerance: 0.01}\n",
            _example(
                "quantity times price, paid orders only",
                {"orders": _rows(_A, _B, _C, (6, "c4", "p1", "paid", 1, 8.0, 8.0, "2025-02-05"))},
                "      - {product_id: p1, revenue: 28.0}\n"
                "      - {product_id: p2, revenue: 30.0}\n",
            ),
        ),
        about="a computed measure and a filter",
    ),
    BuildGoal(
        "top-customers",
        "The 3 customers with the highest total amount, from orders: customer_id and total_amount",
        "SELECT customer_id, sum(amount) t FROM orders GROUP BY 1 ORDER BY t DESC LIMIT 3",
        _intent(
            "top_customers",
            "The 3 customers with the highest total amount, one row each.",
            "orders",
            "customer_id",
            "  customer_id: {type: string, not_null: true}\n"
            "  total_amount: {type: double, tolerance: 0.01}\n",
            _example(
                "the fourth customer is left out",
                {
                    "orders": _rows(
                        _A, _B, _C, _D, (7, "c4", "p1", "paid", 1, 5.0, 5.0, "2025-02-05")
                    )
                },
                "      - {customer_id: c3, total_amount: 120.0}\n"
                "      - {customer_id: c1, total_amount: 50.0}\n"
                "      - {customer_id: c2, total_amount: 30.0}\n",
            ),
        ),
        about="the top N of a total",
    ),
    BuildGoal(
        "large-orders-per-day",
        "Number of orders per day with an amount above 50, from orders",
        "SELECT CAST(order_date AS VARCHAR), count(*) FROM orders WHERE amount > 50 GROUP BY 1",
        _intent(
            "large_orders_per_day",
            "One row per day with how many of its orders have an amount above 50.",
            "orders",
            "order_date",
            "  order_date: {type: string, not_null: true}\n  order_count: {type: bigint, min: 1}\n",
            _example(
                "an order of 50 or less does not count",
                {
                    "orders": _rows(
                        _A,
                        _D,
                        (8, "c4", "p1", "paid", 1, 70.0, 70.0, "2025-02-03"),
                        (9, "c4", "p1", "paid", 1, 50.0, 50.0, "2025-02-03"),
                    )
                },
                '      - {order_date: "2025-02-03", order_count: 2}\n',
            ),
        ),  # fmt: skip
        about="a numeric filter, then a count per day",
    ),
]


# ── is the result right ─────────────────────────────────────────────────────

_MONTH = re.compile(r"^\d{4}-\d{2}$")


def _cell(value: Any) -> Any:
    if value is None or value != value:  # NaN
        return None
    if isinstance(value, bool):
        return value
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        pass
    text = str(value)
    return re.sub(r"[ T]00:00:00(\.0+)?(Z|\+00:00)?$", "", text)


def same_rows(expected: Sequence[Sequence[Any]], got: Sequence[Sequence[Any]]) -> bool:
    """Whether *got* holds the rows of *expected*, whatever its columns are called and in
    whatever order; columns it has besides are allowed, rows are not."""
    if len(expected) != len(got):
        return False
    if not expected:
        return True
    want = [[_cell(v) for v in r] for r in expected]
    have = [[_cell(v) for v in r] for r in got]
    months = [all(isinstance(r[i], str) and _MONTH.match(r[i]) for r in want)
              for i in range(len(want[0]))]  # fmt: skip
    target = sorted(want, key=repr)
    for picked in itertools.permutations(range(len(have[0])), len(want[0])):
        rows = []
        for r in have:
            row = [r[j] for j in picked]
            # A month is the same said as its first day.
            row = [v[:7] if m and isinstance(v, str) and v.endswith("-01") and len(v) == 10 else v
                   for v, m in zip(row, months, strict=True)]  # fmt: skip
            rows.append(row)
        if sorted(rows, key=repr) == target:
            return True
    return False


def reference_rows(root: Path, sql: str) -> List[Tuple[Any, ...]]:
    import duckdb

    with duckdb.connect() as db:
        for name in ("orders", "raw_orders", "customers", "products"):
            path = str(Path(root) / "data" / f"{name}.csv").replace("'", "''")
            db.execute(f"CREATE VIEW {name} AS SELECT * FROM read_csv_auto('{path}')")
        return db.execute(sql).fetchall()


def written_rows(root: Path, env: str, dataset: str) -> List[Tuple[Any, ...]]:
    from ducta_server.data.locate import locate_dataset
    from ducta_server.data.query.reader import QueryReader

    with QueryReader([locate_dataset(Path(root), env, dataset)]) as reader:
        return [tuple(r) for r in reader.select("SELECT * FROM t0", 10_000)[1]]


# ── one case ────────────────────────────────────────────────────────────────


class _Recorder:
    """The provider, remembering whether it ever failed to answer and its tokens."""

    def __init__(self, provider: Any, should_stop: Optional[Callable[[], bool]]) -> None:
        self._provider = provider
        self._should_stop = should_stop
        self.unanswered = ""
        self.cancelled = False
        self.usage: Dict[str, int] = {}

    def complete(self, system: str, messages: List[Any]) -> Any:
        from ducta_server.ai.drafts import add_usage
        from ducta_server.ai.errors import AICancelledError, AIProviderError

        if self._should_stop and self._should_stop():
            self.cancelled = True
            raise AICancelledError("The evaluation was stopped")
        try:
            out = self._provider.complete(system, messages)
        except AIProviderError as e:
            self.unanswered = e.message
            raise
        self.usage = add_usage(self.usage, dict(getattr(out, "usage", {}) or {}))
        return out

    def __getattr__(self, name: str) -> Any:
        return getattr(self._provider, name)


class _GivenIntent:
    """The interpreter of a ``steps`` case: the intent a person would have approved."""

    name, uses_model = "interpreter", False
    description = "A fixed intent."

    def __init__(self, goal: BuildGoal) -> None:
        self.goal = goal

    def run(self, context: Any) -> Any:
        from ducta_server.agents.base import Result

        path = f"intents/{self.goal.id.replace('-', '_')}.intent.yaml"
        return Result(body={"ok": True, "files": {path: self.goal.intent}, "problems": []})


def _write_given_intent(root: Path, goal: Any, artifacts: List[Any]) -> Dict[str, Any]:
    from ducta_server.agents.ledger import latest
    from ducta_server.agents.specialists import _produces

    found = latest(artifacts, "intent")
    files = found.body["files"] if found else {}
    for rel, text in files.items():
        path = Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    catalog = Path(root) / "catalog.yaml"
    entry = f"\n{_produces({'files': files})}:\n  description: The result wanted\n"
    catalog.write_text(catalog.read_text(encoding="utf-8") + entry, encoding="utf-8")
    return {"written": sorted(files)}


@dataclass
class BuildOutcome:
    passed: bool
    state: str
    misses: List[str]
    model_calls: int
    attempts: int
    usage: Dict[str, int]
    unanswered: str = ""


def run_goal(
    root: Path,
    goal: BuildGoal,
    provider: Any,
    *,
    from_intent: bool = False,
    should_stop: Optional[Callable[[], bool]] = None,
) -> BuildOutcome:
    """Carry *goal* through the journey on the template project at *root*, approving
    every gate, and compare the dataset written with the reference."""
    from ducta_server.agents.base import MeteredProvider
    from ducta_server.agents.director import Director
    from ducta_server.agents.ledger import MemoryLedger, latest
    from ducta_server.agents.runtime import GATE_ACTIONS, Runtime
    from ducta_server.agents.specialists import SPECIALISTS, _produces
    from ducta_server.ai.errors import AICancelledError

    for rel, text in sources().items():
        path = Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        before = path.read_text(encoding="utf-8") + "\n" if path.is_file() else ""
        path.write_text(before + text, encoding="utf-8")
    config = Path(root) / "ducta.yaml"
    settings = config.read_text(encoding="utf-8")
    if "engine: pandas" not in settings:
        settings = settings.replace("  mode: local", "  engine: pandas\n  mode: local", 1)
        config.write_text(settings, encoding="utf-8")

    model = _Recorder(provider, should_stop)
    specialists, actions = dict(SPECIALISTS), dict(GATE_ACTIONS)
    if from_intent:
        specialists["interpreter"] = _GivenIntent(goal)
        actions["apply_intent"] = _write_given_intent
    runtime = Runtime(MemoryLedger(), provider_factory=lambda: model, specialists=specialists,
                      gate_actions=actions)  # fmt: skip
    started = runtime.start("eval", goal.request, PERSON)
    director = Director(MeteredProvider(model, calls_left=60, tokens_left=400_000))
    out: Dict[str, Any] = {}
    for _ in range(4):  # three gates, then done
        out = runtime.advance(started.id, root, director)
        if model.cancelled:
            raise AICancelledError("The evaluation was stopped")
        waiting = runtime.status(started.id)["waiting_for"]
        if not waiting or waiting["gate"] == "certified":
            break
        runtime.decide(started.id, root, waiting["gate"], "approved", PERSON)

    ended = runtime.ledger.get_goal(started.id)
    tasks = [t for t in runtime.ledger.tasks(started.id) if t.model_calls]
    misses: List[str] = []
    passed = False
    if ended.state != "validated":
        misses = [f"stopped at '{ended.state}': {ended.note or out.get('reason', '')}"[:600]]
    else:
        intent = latest(runtime.ledger.artifacts(started.id), "intent")
        dataset = _produces(intent.body if intent else {})
        got = written_rows(root, ended.env, dataset)
        expected = reference_rows(root, goal.reference)
        passed = same_rows(expected, got)
        if not passed:
            misses = [f"{dataset} does not hold the right rows: {len(got)} row(s), e.g. "
                      f"{got[:2]}; right: {len(expected)}, e.g. {sorted(expected)[:2]}"]  # fmt: skip
    return BuildOutcome(
        passed=passed,
        state=ended.state,
        misses=misses,
        model_calls=sum(t.model_calls for t in tasks) + director.provider.calls,  # type: ignore[union-attr]
        attempts=len(tasks),
        usage=model.usage,
        unanswered=model.unanswered,
    )
