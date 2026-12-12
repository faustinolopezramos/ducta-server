"""The specialists that call a model: what they hand back when the model answers badly."""

from __future__ import annotations

from types import SimpleNamespace

from ducta_server.agents import audits
from ducta_server.agents.base import Context
from ducta_server.agents.specialists import Architect, _facts_text, _produces
from ducta_server.ai.errors import AIConfigError


def test_an_answer_with_no_blueprint_goes_back_with_its_reason(tmp_path, monkeypatch):
    import ducta_server.ai.agents.architect.design as design_module
    import ducta_server.ai.drafts as drafts_module

    draft = SimpleNamespace(id="d1", ok=False, problems=[])
    monkeypatch.setattr(design_module, "design", lambda *a, **k: draft)
    monkeypatch.setattr(drafts_module, "save_draft", lambda *a, **k: None)

    def no_blueprint(_draft):
        raise AIConfigError("Draft d1 holds no readable blueprint: A blueprint is a mapping")

    monkeypatch.setattr(design_module, "blueprint_of", no_blueprint)
    context = Context(tmp_path, "dev", "g1", "orders per month", inputs={},
                      provider=SimpleNamespace())  # fmt: skip
    result = Architect().run(context)
    assert result.body["ok"] is False
    problems = audits.audit("blueprint", tmp_path, "dev", result.body, {})
    assert problems == ["Draft d1 holds no readable blueprint: A blueprint is a mapping"]


def test_the_models_are_told_each_sources_format_and_the_intents_dataset():
    facts = {"datasets": {"source_data": {"format": "csv", "rows": 508,
                                          "columns": [{"name": "order_id", "kind": "id"}]}}}  # fmt: skip
    assert _facts_text(facts).startswith(
        "- source_data: csv file, 508 rows; columns: order_id (id)"
    )
    intent = {"files": {"intents/x.intent.yaml": "intent: 1\nproduces: gold.etl.x\n"}}
    assert _produces(intent) == "gold.etl.x"
    assert _produces({}) == ""
