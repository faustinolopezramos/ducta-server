"""The semantic model's rules: shapes, the expression grammar, checks, ambiguity, approval."""

from __future__ import annotations

import asyncio
import inspect

import pytest

from ducta_server.understand import dictionary, semantic, suggest

COLUMNS = {"sales": {"amount": "numeric", "status": "categorical", "day": "temporal"}}


class TestExpressions:
    @pytest.mark.parametrize(
        "text, names",
        [
            ("[Net sales] / [Orders]", {"Net sales", "Orders"}),
            ("([A] - [B]) * 100", {"A", "B"}),
            ("-[A] + 2.5 * ([B] / [C])", {"A", "B", "C"}),
        ],
    )
    def test_valid(self, text, names):
        assert semantic.references(text) == names

    def test_the_tree_keeps_precedence(self):
        tree = semantic.parse_expression("[A] - [B] * 2 / (1 + [C])")
        assert tree == ("-", ("metric", "A"),
                        ("/", ("*", ("metric", "B"), ("num", 2.0)),
                         ("+", ("num", 1.0), ("metric", "C"))))  # fmt: skip
        assert semantic.parse_expression("-[A]") == ("neg", ("metric", "A"))

    @pytest.mark.parametrize(
        "text",
        ["__import__('os').system('x')", "[A] ** 2", "[A] +", "([A]", "1 + 2", "A + B",
         "[A]; DROP TABLE x", "sum([A])", "[A] [B]"],
    )  # fmt: skip
    def test_anything_else_is_refused(self, text):
        with pytest.raises(semantic.InvalidBody):
            semantic.references(text)


class TestBodies:
    def test_a_metric_is_an_aggregation_or_an_expression(self):
        with pytest.raises(semantic.InvalidBody, match="needs a column"):
            semantic.parse_body("metric", {"aggregation": "avg", "dataset": "sales"})
        with pytest.raises(semantic.InvalidBody, match="nothing else"):
            semantic.parse_body("metric", {"expression": "[A]", "dataset": "sales"})
        assert semantic.parse_body("metric", {"aggregation": "count", "dataset": "sales"})

    def test_unknown_keys_and_operators_are_refused(self):
        with pytest.raises(semantic.InvalidBody, match="sql"):
            semantic.parse_body("metric", {"aggregation": "count", "dataset": "s", "sql": "x"})
        with pytest.raises(semantic.InvalidBody):
            semantic.parse_body("metric", {"aggregation": "count", "dataset": "s",
                                           "filters": [{"column": "a", "op": "like", "value": "%"}]})  # fmt: skip
        with pytest.raises(semantic.InvalidBody, match="list"):
            semantic.parse_body("metric", {"aggregation": "count", "dataset": "s",
                                           "filters": [{"column": "a", "op": "in", "value": "x"}]})  # fmt: skip

    def test_a_hierarchy_has_two_levels_or_more(self):
        assert semantic.parse_body("dimension", {"dataset": "s", "levels": ["year", "month"]})
        with pytest.raises(semantic.InvalidBody):
            semantic.parse_body("dimension", {"dataset": "s", "levels": ["year"]})


class TestProblems:
    def test_columns_and_types_must_fit(self):
        body = {"aggregation": "sum", "dataset": "sales", "column": "status"}
        assert "numeric" in semantic.problems("metric", body, COLUMNS, {})[0]
        body = {"aggregation": "sum", "dataset": "sales", "column": "nope"}
        assert "no column 'nope'" in semantic.problems("metric", body, COLUMNS, {})[0]
        body = {"aggregation": "count", "dataset": "other"}
        assert "not profiled" in semantic.problems("metric", body, COLUMNS, {})[0]

    def test_a_metric_is_placed_in_time_by_a_date_column(self):
        body = {"aggregation": "sum", "dataset": "sales", "column": "amount", "time_column": "day"}
        assert semantic.problems("metric", semantic.parse_body("metric", body), COLUMNS, {}) == []
        body["time_column"] = "amount"
        assert "holds numeric, not dates" in semantic.problems("metric", body, COLUMNS, {})[0]
        body["time_column"] = "nope"
        assert "no column 'nope'" in semantic.problems("metric", body, COLUMNS, {})[0]
        with pytest.raises(semantic.InvalidBody, match="nothing else"):
            semantic.parse_body("metric", {"expression": "[A]", "time_column": "day"})

    def test_a_derived_metric_names_existing_metrics_without_a_cycle(self):
        metrics = {
            "A": {"expression": "[B] * 2"},
            "B": {"aggregation": "count", "dataset": "sales"},
        }
        assert semantic.problems("metric", {"expression": "[A] / [B]"}, COLUMNS, metrics, "C") == []
        assert (
            "no metric named Z"
            in semantic.problems("metric", {"expression": "[Z]"}, COLUMNS, metrics, "C")[0]
        )
        metrics["B"] = {"expression": "[C] + 1"}
        assert (
            "refers back"
            in semantic.problems("metric", {"expression": "[A]"}, COLUMNS, metrics, "C")[0]
        )

    def test_a_rule_check_is_a_ducta_check_with_its_parameters(self):
        good = {
            "description": "x",
            "dataset": "sales",
            "check": {"range": {"column": "amount", "min": 0}},
        }
        assert semantic.problems("rule", good, COLUMNS, {}) == []
        bad = {
            "description": "x",
            "dataset": "sales",
            "check": {"range": {"column": "amount", "min_val": 0}},
        }
        assert "no parameter 'min_val'" in semantic.problems("rule", bad, COLUMNS, {})[0]
        unknown = {"description": "x", "dataset": "sales", "check": {"rm_rf": {}}}
        assert "not a Ducta check" in semantic.problems("rule", unknown, COLUMNS, {})[0]


def test_ambiguity_is_reported_never_resolved():
    objects = [
        {"kind": "metric", "name": "Invoiced total", "body": {"synonyms": ["Ventas"]}},
        {"kind": "metric", "name": "Net sales", "body": {}},
        {"kind": "synonym", "name": "ventas ", "body": {"targets": ["Net sales"]}},
        {"kind": "metric", "name": "Orders", "body": {"synonyms": ["pedidos"]}},
    ]
    assert semantic.ambiguous(objects) == {"ventas": ["Invoiced total", "Net sales"]}


class TestStoreGuards:
    def test_no_revision_is_created_approved(self):
        from ducta_server.server.db.stores.understand_store import UnderstandStore

        store = UnderstandStore()
        for call in (
            store.create_object("p", kind="metric", name="x", body={}, status="approved",
                                origin="ai", author_id=None, author_name=None),
            store.add_revision("p", "o", body={}, status="approved", origin="ai",
                               author_id=None, author_name=None),
        ):  # fmt: skip
            with pytest.raises(ValueError, match="draft or suggested"):
                asyncio.run(call)

    def test_the_ai_path_writes_suggestions_only(self):
        """Approving is ``decide_revision`` / ``decide_relationship``; the AI path calls neither."""
        from ducta_server.server.routes import understand

        route = inspect.getsource(understand.ask_for_suggestions)
        assert '"status": "suggested"' in route
        for text in (route, inspect.getsource(suggest)):
            assert "decide_revision" not in text and "decide_relationship" not in text


def test_a_csv_dictionary_cell_never_starts_a_formula():
    rows = [{"dataset": "d", "column": "=HYPERLINK(1)", "examples": ["+1", "@x"], "rules": []}]
    text = dictionary.to_csv(rows)
    assert "'=HYPERLINK" in text and "'+1; @x" in text


def test_a_column_approved_as_personal_data_is_hidden_everywhere_at_once():
    from ducta_server.understand import profiles

    objects = [
        {"kind": "column", "name": "s.c", "state": "active",
         "approved": {"body": {"dataset": "s", "column": "Email", "classification": "pii"}}},
        {"kind": "column", "name": "s.d", "state": "active", "approved": None,
         "current": {"body": {"dataset": "s", "column": "nombre", "classification": "pii"}}},
    ]  # fmt: skip
    assert semantic.approved_pii(objects) == {"s": {"email"}}  # a draft is not approved yet
    profile = {"row_count": 2, "columns": [
        {"name": "Email", "kind": "categorical", "top_values": {"a@b.c": 1}, "distinct_count": 2},
        {"name": "zona", "kind": "categorical", "top_values": {"Norte": 2}, "distinct_count": 1, "pii": True},
    ]}  # fmt: skip
    seen = suggest.facts({}, {"s": profile}, {}, [], objects)
    columns = {c["name"]: c for c in seen["tables"][0]["columns"]}
    assert columns["Email"].get("personal_data") and "values" not in columns["Email"]
    profiles.hide(profile, {"email"})
    assert profile["columns"][0]["top_values"] == {} and profile["columns"][0]["pii"] is True
    assert profile["columns"][1]["pii"] is True  # hiding is additive, never undone
