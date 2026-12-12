"""The stage plan check (no model): every problem is said so a specialist can act on it,
and a broken node never stops the check of the others."""

from __future__ import annotations

from ducta_server.agents.engine_access import check_plan

SOURCES = {"source_data": ["order_id", "category", "amount", "order_date"]}


def _plan(**nodes):
    return {"pipelines": {"orders": {"nodes": nodes}}}


def test_a_node_reading_a_broken_nodes_output_is_reported_not_a_crash(tmp_path):
    plan = _plan(
        with_month={"inputs": {"src": "source_data"}, "outputs": ["silver.orders_with_month"],
                    "steps": [{"select": ["no_such_column"]}]},
        summary={"inputs": {"src": "silver.orders_with_month"}, "outputs": ["gold.summary"],
                 "steps": [{"aggregate": {"by": ["category"], "measures": {"n": "count(*)"}}}]},
    )  # fmt: skip
    problems, _known = check_plan(tmp_path, "dev", plan, SOURCES)
    assert any(p.startswith("node with_month:") for p in problems)
    assert any(
        p == "node summary: reads silver.orders_with_month, which a node with problems writes; "
        "fix that node first"
        for p in problems
    )


def test_an_unknown_dataset_is_refused_with_what_may_be_read(tmp_path):
    plan = _plan(
        summary={"inputs": {"src": "bronze.raw_data"}, "outputs": ["gold.summary"], "steps": []},
    )
    problems, _known = check_plan(tmp_path, "dev", plan, SOURCES)
    assert problems == [
        "no dataset exists or is written for: bronze.raw_data. Read only the source datasets "
        "(source_data) or a dataset an earlier node writes"
    ]


def test_a_refused_function_is_named_as_written_with_what_to_use(tmp_path):
    plan = _plan(
        months={"inputs": {"src": "source_data"}, "outputs": ["silver.orders_by_month"],
                "steps": [{"derive": {"month": "date_format(order_date, 'yyyy-MM')"}}]},
    )  # fmt: skip
    problems, _known = check_plan(tmp_path, "dev", plan, SOURCES)
    assert len(problems) == 1
    assert (
        "(date_format) is not allowed: for a 'YYYY-MM' month use substr(col, 1, 7)" in problems[0]
    )


def test_a_dataset_an_earlier_pipeline_wrote_can_be_read(tmp_path, monkeypatch):
    from ducta_server.agents import engine_access

    written = {"silver.orders_clean": ["order_id", "category", "amount", "order_date"]}

    def columns_of(_root, _env, dataset):
        if dataset not in written:
            raise FileNotFoundError(dataset)
        return written[dataset]

    monkeypatch.setattr(engine_access, "dataset_columns", columns_of)
    plan = _plan(
        summary={"inputs": {"src": "silver.orders_clean"}, "outputs": ["gold.summary"],
                 "steps": [{"aggregate": {"by": ["category"], "measures": {"n": "count(*)"}}}]},
        other={"inputs": {"src": "bronze.never_written"}, "outputs": ["gold.other"], "steps": []},
    )  # fmt: skip
    columns = engine_access.with_read_datasets(tmp_path, "dev", plan, SOURCES)
    assert columns["silver.orders_clean"] == written["silver.orders_clean"]
    assert "bronze.never_written" not in columns  # the check says it does not exist
    problems, _known = check_plan(tmp_path, "dev", plan, columns)
    assert problems and problems[0].startswith(
        "no dataset exists or is written for: bronze.never_written"
    )
