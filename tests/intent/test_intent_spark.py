"""Proving code against an intent on real Spark, and compiling with a scripted model."""

from __future__ import annotations

from pathlib import Path
from typing import List

import pytest

from ducta_server.intent.verify import run_verify, verify_project

from .conftest import GOOD_CODE, WRONG_DAY_CODE, make_project, write_code

pytestmark = pytest.mark.spark


# ── compiling with a scripted model ─────────────────────────────────────────


class ScriptedModel:
    def __init__(self, *modules: str):
        from ducta_server.ai.config import AIConfig

        self.config = AIConfig(
            provider="ollama", model="scripted", base_url="http://localhost:1/v1"
        )
        self.answers = [
            f"```python file=pipelines/daily_store_sales.py\n{m}\n```\nDone." for m in modules
        ]
        self.calls: List[list] = []

    def complete(self, system, messages):
        from ducta_server.ai.providers import Completion

        self.calls.append(list(messages))
        return Completion(text=self.answers.pop(0), model="scripted")

    def list_models(self):
        return ["scripted"]


def test_compile_sends_failed_examples_back_then_applies_and_locks(project: Path, monkeypatch):
    from ducta_server.ai.builder import apply_draft
    from ducta_server.intent.compile import compile_intent
    from ducta_server.intent.lock import IN_SYNC, intent_state, read_lock

    monkeypatch.setenv("DUCTA_HOME", str(project / ".home"))
    model = ScriptedModel(WRONG_DAY_CODE, GOOD_CODE)
    draft = compile_intent(project, "daily_store_sales", model)
    assert draft.kind == "intent" and draft.ok and len(draft.attempts) == 2
    feedback = model.calls[1][-1].content
    assert "Example 'a return subtracts from its sale day' failed" in feedback
    assert "'net_amount': 80.0" in feedback
    # A rule that fails on real data goes back by name, never with the data's values.
    assert "a2" not in feedback and "7.25" not in feedback
    assert draft.verification["examples_passed"] == 2
    assert draft.evidence.startswith("Proved without a model: examples 2/2")

    apply_draft(project, draft)
    lock = read_lock(project, "daily_store_sales")
    assert lock.edited_by == "model" and lock.compiler["model"] == "scripted"
    assert lock.compiler["attempts"] == 2
    assert intent_state(project, "daily_store_sales").state == IN_SYNC


def test_a_draft_whose_intent_changed_is_not_applied(project: Path, monkeypatch):
    from ducta_server.ai.builder import apply_draft
    from ducta_server.ai.errors import AIConflictError
    from ducta_server.intent.compile import compile_intent

    monkeypatch.setenv("DUCTA_HOME", str(project / ".home"))
    draft = compile_intent(project, "daily_store_sales", ScriptedModel(GOOD_CODE))
    assert draft.ok
    path = project / "intents" / "daily_store_sales.intent.yaml"
    path.write_text(path.read_text().replace("row_count: {min: 1}", "row_count: {min: 3}"))
    with pytest.raises(AIConflictError, match="changed after draft"):
        apply_draft(project, draft)


def test_an_intent_draft_writes_only_its_own_files(project: Path, monkeypatch):
    from ducta_server.ai.apply import unwritable as _unwritable
    from ducta_server.intent.compile import compile_intent

    monkeypatch.setenv("DUCTA_HOME", str(project / ".home"))
    draft = compile_intent(project, "daily_store_sales", ScriptedModel(GOOD_CODE))
    draft.files["pipelines/other.py"] = "x = 1\n"
    draft.base["pipelines/other.py"] = None
    assert any("an intent draft only writes" in why for why in _unwritable(project, draft))


CATEGORY_TOTALS = """\
from pyspark.sql import functions as F


def category_totals(source_data, **kwargs):
    kept = source_data.where(F.col("amount").isNotNull() & (F.col("amount") > 0))
    return kept.groupBy("category").agg(
        F.count("*").alias("orders"),
        F.sum("amount").cast("decimal(12,2)").alias("total_amount"),
    )
"""


def test_the_intent_eval_case_passes_with_code_that_answers_it(tmp_path: Path, monkeypatch):
    from ducta_server.ai.evals import make_template, run_case, select

    monkeypatch.setenv("DUCTA_HOME", str(tmp_path / ".home"))
    root = make_template(tmp_path)
    model = ScriptedModel(CATEGORY_TOTALS)
    model.answers = [a.replace("daily_store_sales.py", "category_totals.py") for a in model.answers]
    result = run_case(root, select(["intent-category-totals"])[0], model)
    assert result.passed, result.misses
    assert result.attempts == 1


def test_revising_an_intent_draft_proves_the_revision(project: Path, monkeypatch):
    from ducta_server.ai.builder import apply_draft, revise
    from ducta_server.intent.compile import compile_intent
    from ducta_server.intent.lock import read_lock

    monkeypatch.setenv("DUCTA_HOME", str(project / ".home"))
    first = compile_intent(
        project, "daily_store_sales", ScriptedModel(WRONG_DAY_CODE), max_attempts=1
    )
    assert not first.ok and first.verification is not None
    second = revise(project, first, "subtract returns on the sale day", ScriptedModel(GOOD_CODE))
    assert second.ok and second.kind == "intent" and second.revision_of == first.id
    assert second.evidence.startswith("Proved without a model")
    apply_draft(project, second)
    assert read_lock(project, "daily_store_sales").compiler["attempts"] == 1
