"""The data analyst: a model writes a plan, never SQL; whatever provider it is, the same
code checks, compiles and runs it. No real model runs here."""

from __future__ import annotations

import ast
import json
import sys
import types
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, List

import httpx
import pytest

from ducta_server.ai.providers import Completion
from ducta_server.analyst import agents, interpret

TOP_FIVE = {
    "action": "plan", "language": "es",
    "plan": {"intent": "ranking", "metrics": ["Unidades vendidas"], "dimensions": ["Producto"],
             "period": {"relative": "this_month"}, "limit": 5},
}  # fmt: skip


class Scripted:
    """A provider that answers from a script and keeps what it was sent."""

    def __init__(self, *answers: Any) -> None:
        self.answers: List[Any] = list(answers)
        self.sent: List[Any] = []

    def complete(self, system, messages):
        self.sent.append((system, messages))
        answer = self.answers.pop(0) if self.answers else "Las ventas suben."
        text = answer if isinstance(answer, str) else json.dumps(answer)
        return Completion(text=text, model="scripted-1")

    def list_models(self):
        return ["scripted-1"]


def _ask(
    scope, provider, question="¿Cuáles fueron mis cinco productos más vendidos este mes?", **kw
):
    context = agents.AnalystContext(scope=scope, provider=provider, provider_name="fake", **kw)
    return agents.get().answer(question, context), context.trace


def test_a_question_becomes_an_answer(scope):
    provider = Scripted(TOP_FIVE, "Producto A lidera con 120 unidades.")
    answer, trace = _ask(scope, provider)
    assert answer["status"] == "answered" and answer["language"] == "es"
    assert answer["result"]["row_count"] == 5 and answer["chart"]["type"] == "bar"
    assert answer["summary"] == "Producto A lidera con 120 unidades."
    assert trace["model"] == "scripted-1" and trace["sql"].startswith("SELECT")
    assert trace["interpretation"] == [TOP_FIVE]


def test_what_the_model_sees(scope):
    provider = Scripted(TOP_FIVE, "ok")
    _ask(scope, provider)
    facts = json.loads(provider.sent[0][1][0].content)["facts"]
    assert facts["today"] == "2026-11-15"
    assert {m["name"] for m in facts["metrics"]} == {
        "Unidades vendidas",
        "Ingresos",
        "Pedidos",
        "Ticket medio",
    }
    client_columns = next(t for t in facts["tables"] if t["table"] == "sources.clientes")["columns"]
    assert {"name": "nombre", "personal_data": True}.items() <= next(
        c for c in client_columns if c["name"] == "nombre"
    ).items()
    text = json.dumps(facts)
    assert "Cliente 1" not in text and "Producto A" not in text  # never values
    summary_input = json.loads(provider.sent[1][1][0].content)
    assert summary_input["row_count"] == 5  # the aggregated result, at most 20 rows


def test_a_wrong_name_is_retried_then_refused(scope):
    invented = {"action": "plan", "plan": {"intent": "value", "metrics": ["Margen bruto"]}}
    provider = Scripted(invented, invented)
    answer, trace = _ask(scope, provider, "¿Cuál es mi margen?")
    assert answer["status"] == "unsupported" and "Margen bruto" in answer["reason"]
    retry = provider.sent[1][1]
    assert retry[1].role == "assistant" and "no approved metric" in retry[2].content
    assert "sql" not in trace  # nothing ran


def test_a_retry_that_fixes_the_name_is_answered(scope):
    provider = Scripted({"action": "plan", "plan": {"intent": "value", "metrics": ["Ventas"]}},
                        {"action": "plan", "plan": {"intent": "value", "metrics": ["Ingresos"]}}, "x")  # fmt: skip
    answer, _ = _ask(scope, provider, "¿Cuánto vendí?")
    assert answer["status"] == "answered" and answer["metrics"][0]["name"] == "Ingresos"


def test_the_model_cannot_send_sql(scope):
    sneaky = {"action": "plan", "plan": {**TOP_FIVE["plan"], "sql": "DROP TABLE t0"}}
    answer, trace = _ask(scope, Scripted(sneaky, "SELECT * FROM t0"))
    assert answer["status"] == "unsupported" and "sql" not in trace


def test_ambiguous_words_ask_back(scope):
    scope.vocabulary.terms["ventas"] = {"Ingresos", "Unidades vendidas"}
    plan = {"action": "plan", "plan": {"intent": "value", "metrics": ["ventas"]}}
    answer, _ = _ask(scope, Scripted(plan), "¿Cuáles fueron mis ventas?")
    assert answer["status"] == "clarify"
    assert answer["clarify"]["options"] == ["Ingresos", "Unidades vendidas"]
    asked = {
        "action": "clarify",
        "question": "¿Ingresos o unidades?",
        "options": ["Ingresos", "Unidades vendidas"],
    }
    answer, _ = _ask(scope, Scripted(asked), "¿Cuáles fueron mis ventas?")
    assert answer["clarify"]["question"] == "¿Ingresos o unidades?"


def test_the_model_may_say_it_cannot(scope):
    answer, _ = _ask(
        scope,
        Scripted({"action": "unsupported", "reason": "No hay sucursales"}),
        "¿Qué sucursal rinde menos?",
    )
    assert answer == {"status": "unsupported", "question": "¿Qué sucursal rinde menos?", "language": "en",
                      "reason": "No hay sucursales"}  # fmt: skip


def test_a_follow_up_sees_the_conversation(scope):
    last_month = {
        "action": "plan",
        "plan": {**TOP_FIVE["plan"], "period": {"relative": "last_month"}},
    }
    provider = Scripted(last_month, "ok")
    history = [{"question": "top 5 este mes", "plan": TOP_FIVE["plan"]}]
    answer, _ = _ask(scope, provider, "¿y el mes pasado?", history=history)
    assert json.loads(provider.sent[0][1][0].content)["facts"]["conversation"] == history
    assert answer["period"]["label"] == "October 2026"


def test_no_summary_from_personal_data(scope):
    scope.can_read_pii = True
    plan = {"action": "plan", "plan": {"intent": "breakdown", "metrics": ["Ingresos"],
                                       "dimensions": ["sources.clientes.nombre"]}}  # fmt: skip
    provider = Scripted(plan)
    answer, _ = _ask(scope, provider)
    assert answer["status"] == "answered" and answer["summary"] is None
    assert len(provider.sent) == 1  # the names never went to the model


def _openai(answers: List[str]):
    from ducta_server.ai.config import build_config
    from ducta_server.ai.providers import OpenAICompatibleProvider

    def handler(request: httpx.Request) -> httpx.Response:
        text = answers.pop(0)
        return httpx.Response(200, json={"model": "gpt-x", "choices": [
            {"message": {"content": text}, "finish_reason": "stop"}]})  # fmt: skip

    config = build_config("openai_compatible", model="gpt-x", base_url="http://localhost:9/v1")
    return OpenAICompatibleProvider(
        config,
        client=httpx.Client(base_url=config.base_url, transport=httpx.MockTransport(handler)),
    )


def _anthropic(answers: List[str], monkeypatch):
    from ducta_server.ai.config import build_config
    from ducta_server.ai.providers import AnthropicProvider

    module = types.ModuleType("anthropic")
    for name in (
        "AuthenticationError",
        "NotFoundError",
        "RateLimitError",
        "APIStatusError",
        "APIConnectionError",
    ):
        setattr(module, name, type(name, (Exception,), {}))
    module.APITimeoutError = type("APITimeoutError", (module.APIConnectionError,), {})
    monkeypatch.setitem(sys.modules, "anthropic", module)

    def create(**kwargs):
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=answers.pop(0))], stop_reason="end_turn",
            model="claude-x", usage=SimpleNamespace(input_tokens=1, output_tokens=1),
        )  # fmt: skip

    @contextmanager
    def stream(**kwargs):
        response = create(**kwargs)
        yield SimpleNamespace(get_final_message=lambda: response)

    messages = SimpleNamespace(create=create, stream=stream)
    client = SimpleNamespace(beta=SimpleNamespace(messages=messages), messages=messages)
    return AnthropicProvider(build_config("anthropic", model="claude-x"), "k", client=client)


def test_any_provider_takes_the_same_path(scope, monkeypatch):
    """Swapping providers changes nothing outside ducta_server.ai.providers."""
    rows = []
    for provider in (
        Scripted(TOP_FIVE, "ok"),
        _openai([json.dumps(TOP_FIVE), "ok"]),
        _anthropic([json.dumps(TOP_FIVE), "ok"], monkeypatch),
    ):
        answer, trace = _ask(scope, provider)
        assert answer["status"] == "answered", answer
        rows.append((answer["result"]["rows"], trace["sql"]))
    assert rows[0] == rows[1] == rows[2]


SRC = Path(agents.__file__).parent


def test_no_path_runs_text_from_a_model():
    """Guard: the only statement the analyst runs is the validated rendering of the compiled
    plan. Nothing in analyst/ calls eval/exec, and Reader.select is called once, in answering.py,
    with ``checked.sql`` (validate(compiled.sql, …))."""
    calls = []
    for path in SRC.glob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
                assert name not in ("eval", "exec", "execute", "sql_query"), f"{path.name}: {name}"
                if name == "select" and path.name == "answering.py":
                    calls.append(ast.unparse(node))
    assert calls == ["rd.select(checked.sql, checked.limit)"]
    engine_text = (SRC / "answering.py").read_text()
    assert "checked = validate(\n            compiled.sql," in engine_text
    assert "interpret" not in engine_text  # the engine never sees a model's text


def test_an_answer_cut_short_is_retried_then_refused_not_a_crash(scope):
    class CutShort(Scripted):
        def complete(self, system, messages):
            self.sent.append((system, messages))
            return Completion(text='{"action": "pl', model="scripted-1", truncated=True)

    answer, trace = _ask(scope, CutShort())
    assert answer["status"] == "unsupported" and "cut short" in answer["reason"]
    assert "sql" not in trace
