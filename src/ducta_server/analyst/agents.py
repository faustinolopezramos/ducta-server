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

Analyst agents (ADR 0006): one interface, a registry, one agent implemented.

An analyst answers a question within a :class:`AnalystContext`. It may ask its model
for a plan, but it computes only through :func:`answering.answer_plan`, which applies the
permissions, the safe-query contract and the limits; no agent has another way to the
data. Future agents (BI, predictive, data quality, business advisor) implement the
same :class:`Analyst` and register here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Mapping, Optional, Protocol, Sequence

from ducta_server.analyst import answering, interpret
from ducta_server.analyst.errors import Ambiguous, Unsupported
from ducta_server.analyst.plan import InvalidPlan
from ducta_server.analyst.resolve import resolve


@dataclass
class AnalystContext:
    scope: answering.Scope
    #: An ``LLMProvider`` (``ducta_server.ai.providers``); any provider, the same code path.
    provider: Any
    provider_name: Optional[str] = None
    #: Earlier turns: ``[{"question", "plan"}]``, oldest first.
    history: Sequence[Mapping[str, Any]] = field(default_factory=list)
    #: Ask the model for a one-sentence answer from the aggregated result.
    summarize: bool = True
    #: Filled while answering, for the audit: the model's answers, the plan, the SQL…
    trace: Dict[str, Any] = field(default_factory=dict)


class Analyst(Protocol):
    name: str
    description: str

    def answer(self, question: str, context: AnalystContext) -> Dict[str, Any]: ...


def _not_answered(status: str, question: str, language: str, **extra: Any) -> Dict[str, Any]:
    return {"status": status, "question": question, "language": language, **extra}


class DataAnalyst:
    """Questions about the approved metrics: values, rankings, breakdowns, trends,
    comparisons and shares."""

    name = "data_analyst"
    description = "Answers questions with the approved metrics of the semantic model."

    #: Tries of a model answer that does not validate before saying it cannot answer.
    attempts = 2

    def answer(self, question: str, context: AnalystContext) -> Dict[str, Any]:
        scope, trace = context.scope, context.trace
        trace.update(provider=context.provider_name, interpretation=[])
        facts = interpret.facts(scope.vocabulary, scope.today, context.history)
        retry = None
        decision: Optional[interpret.Decision] = None
        problem = ""
        for _ in range(self.attempts):
            data: Optional[Dict[str, Any]] = None
            text = ""
            try:
                text, model = interpret.ask(context.provider, question, facts, retry)
                trace["model"] = model
                data = interpret.parse_answer(text)
                decision = interpret.decide(data)
                if decision.plan is not None:
                    # Names are checked before anything runs; a wrong name is retried.
                    resolve(
                        decision.plan, scope.vocabulary, today=scope.today,
                        can_read_pii=scope.can_read_pii,
                    )  # fmt: skip
                trace["interpretation"].append(data)
                break
            except Ambiguous as e:
                trace["interpretation"].append(data)
                return _not_answered(
                    "clarify", question, decision.language if decision else "en",
                    clarify={"question": e.message, "options": e.options},
                )  # fmt: skip
            except (InvalidPlan, Unsupported, ValueError) as e:
                trace["interpretation"].append(
                    data if data is not None else {"unusable": text[:2000]}
                )
                problem = (
                    getattr(e, "message", None) or "; ".join(getattr(e, "problems", [])) or str(e)
                )
                suggestions = getattr(e, "suggestions", [])
                if suggestions:
                    problem += f" (close names: {', '.join(suggestions)})"
                retry = (text or "(no answer)", problem)
                decision = None
        if decision is None:
            return _not_answered(
                "unsupported", question, "en",
                reason=f"The question could not be turned into a plan over the approved model: {problem}",
            )  # fmt: skip
        if decision.action == "clarify":
            return _not_answered(
                "clarify", question, decision.language,
                clarify={"question": decision.question, "options": decision.options},
            )  # fmt: skip
        if decision.action == "unsupported":
            return _not_answered("unsupported", question, decision.language, reason=decision.reason)

        assert decision.plan is not None
        answer = answering.answer_plan(decision.plan, scope, trace)
        answer.update(
            question=question, language=decision.language, model=trace.get("model"),
            provider=context.provider_name,
        )  # fmt: skip
        if context.summarize and answer["result"]["rows"] and not answer["personal_data"]:
            try:
                answer["summary"] = interpret.summarize(
                    context.provider, question, decision.language, answer
                )
            except Exception as e:  # noqa: BLE001 — the answer stands without its sentence
                answer["warnings"].append(f"The model's summary could not be written: {e}")
        return answer


#: Analysts by name. Only the data analyst exists in this phase.
ANALYSTS: Dict[str, type] = {DataAnalyst.name: DataAnalyst}


def get(name: str = DataAnalyst.name) -> Analyst:
    try:
        return ANALYSTS[name]()  # type: ignore[no-any-return]
    except KeyError:
        raise Unsupported(f"There is no analyst '{name}' ({', '.join(ANALYSTS)}).") from None
