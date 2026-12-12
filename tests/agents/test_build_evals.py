"""The ten requests the builder is measured with: each reference intent agrees with its
reference SQL, and the comparison forgives names but not rows."""

from __future__ import annotations

import pytest
import yaml

from ducta_server.agents.evals import GOALS, reference_rows, same_rows, sources
from ducta_server.intent.spec import parse_intent

pytest.importorskip("duckdb")


def test_ten_goals_whose_references_run(tmp_path):
    assert len(GOALS) == len({g.id for g in GOALS}) == 10
    for rel, text in sources().items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    for g in GOALS:
        assert reference_rows(tmp_path, g.reference), g.id


@pytest.mark.parametrize("goal", GOALS, ids=lambda g: g.id)
def test_each_reference_gives_its_intents_examples(goal, tmp_path):
    """The SQL and the examples are two statements of one request: they must agree."""
    import csv

    intent, problems = parse_intent("x", yaml.safe_load(goal.intent))
    assert intent is not None, problems
    data = tmp_path / "data"
    data.mkdir()
    for example in intent.examples:
        for rel, text in sources().items():  # every file the views read, then the example's
            if rel.startswith("data/"):
                (tmp_path / rel).write_text(text)
        for name, rows in example.given.items():
            with (data / f"{name}.csv").open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
        got = reference_rows(tmp_path, goal.reference)
        assert same_rows([list(r.values()) for r in example.expect], got), (goal.id, got)


def test_rows_are_compared_by_value_not_by_column_name_or_order():
    right = [("2025-01", 2, 50.0), ("2025-02", 1, 30.0)]
    assert same_rows(right, [(30.001, 1, "2025-02-01"), (50, 2, "2025-01-01")])
    assert same_rows(right, [("x", "2025-01", 2, 50.0), ("y", "2025-02", 1, 30.0)])
    assert not same_rows(right, right[:1])
    assert not same_rows(right, [("2025-01", 3, 50.0), ("2025-02", 1, 30.0)])


def test_the_eval_command_knows_the_suites():
    from ducta_server.ai.evals import CASES, select, suite

    assert [c.id for c in select(["build-top-customers"])] == ["build-top-customers"]
    assert len(suite("build")) == len(suite("steps")) == 10
    assert suite("drafts") == CASES  # the default does not run pipelines
