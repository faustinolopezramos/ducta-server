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

A question in natural language → a decision: a plan, a question back, or "this cannot
be answered with what is defined".

What the model receives (:func:`facts`): approved metrics and dimensions, ambiguous
terms, column names, types and roles, confirmed relationships, approved descriptions
and context, today's date, and the earlier questions and plans of the conversation,
all through Ducta's redaction (``ducta.redact_text``). Never rows, never values of personal data, never
credentials. What it answers is JSON validated as a plan; it never writes SQL.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ducta_server.analyst.plan import AnalyticPlan, parse_plan
from ducta_server.analyst.vocabulary import Vocabulary
from ducta_server.understand.suggest import parse_answer  # noqa: F401 — re-exported

#: Earlier turns of a conversation the model sees, newest last.
HISTORY_TURNS = 4
#: Rows of a result the model sees to write its summary.
SUMMARY_ROWS = 20

SYSTEM = """You are the data analyst of one company. You turn a business question into \
an analytic plan over the company's APPROVED semantic model, given as JSON facts. You \
never see rows and you never write SQL: the plan is compiled and checked by code.

Answer with ONE JSON object and nothing else, one of:
{"action": "plan", "language": "<ISO code of the question's language>", "plan": PLAN}
{"action": "clarify", "language": "..", "question": "<a short question back>",
 "options": ["<metric or dimension names to choose from>"]}
{"action": "unsupported", "language": "..", "reason": "<what is missing, in the
 question's language>"}

PLAN = {"intent": "value|ranking|breakdown|trend|compare|share",
        "metrics": ["<metric names, exactly as in facts.metrics>"],
        "dimensions": ["<facts.dimensions names, or dataset.column from facts.tables>"],
        "filters": [{"column": "<dimension or dataset.column>",
                     "op": "= != < <= > >= in not_in is_null not_null", "value": ...}],
        "period": {"relative": "today|yesterday|this_week|last_week|this_month|last_month|
                   this_quarter|last_quarter|this_year|last_year|last_7_days|last_30_days|
                   last_90_days|last_12_months|all_time"}
                  or {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"} or null,
        "compare_to": "previous_period|previous_year" or null,
        "grain": "day|week|month|quarter|year" or null,
        "sort_by": "metric|change|dimension" or null,
        "order": "desc|asc" or null (null: highest first; A to Z when sorting by
                 dimension), "limit": <1-1000> or null}

How to read questions:
- "my sales this month" → value of the sales metric, period this_month.
- "the five products that sell most this month" → ranking, dimension product, limit 5.
- "how did sales evolve" → trend, grain month (or the grain the question says).
- "which products are selling less" → compare with previous_period, sort_by change,
  order asc, with the period the question says (default this_month).
- "share of each region" → share; "by branch" → breakdown.
- A word in facts.ambiguous_terms means several metrics: answer clarify with those
  options, unless the conversation already chose one.
- Follow-ups ("and last month?", "only in Madrid") change the last plan of
  facts.conversation: return the complete new plan.
- Use only names in the facts, exactly as written. Never invent a metric, a table or a
  column; if the question needs one that is not there, answer unsupported and say which.
- Never compute dates yourself beyond writing explicit dates the question gives."""

SUMMARY = """You write the one- or two-sentence answer of a business question from its \
result. Use only the numbers given, with their units; round sensibly; do not give advice \
and do not explain the method (that is shown separately). Write in the language given. \
Answer with the sentences only."""


@dataclass
class Decision:
    action: str
    language: str = "en"
    plan: Optional[AnalyticPlan] = None
    question: str = ""
    options: List[str] = field(default_factory=list)
    reason: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)


def _redact(value: Any) -> str:
    from ducta import redact_text

    return str(redact_text(str(value)))[:400]


def facts(
    vocab: Vocabulary, today: date, history: Sequence[Mapping[str, Any]] = ()
) -> Dict[str, Any]:
    """What the model is told about the company (no rows, no personal values)."""
    metrics = [
        {
            "name": m.name,
            "description": _redact(m.body.get("description", "")),
            "unit": m.body.get("unit"),
            "formula": _redact(m.formula),
            "table": m.body.get("dataset"),
            "dated": bool(m.body.get("time_column") or m.body.get("expression")),
            "synonyms": list(m.body.get("synonyms", [])),
        }
        for m in vocab.metrics.values()
    ]
    dimensions = [
        {
            "name": d.name,
            "table": d.dataset,
            "columns": d.columns,
            "description": _redact(d.description),
        }
        for d in vocab.dimensions.values()
    ]
    tables = [
        {
            "table": dataset,
            "columns": [
                {
                    "name": column,
                    "type": kind,
                    "role": vocab.roles.get(dataset, {}).get(column),
                    **({"personal_data": True} if vocab.is_pii(dataset, column) else {}),
                    **(
                        {"description": _redact(vocab.descriptions[dataset][column])}
                        if column in vocab.descriptions.get(dataset, {})
                        else {}
                    ),
                }
                for column, kind in columns.items()
            ],
        }
        for dataset, columns in vocab.columns.items()
    ]
    return {
        "today": today.isoformat(),
        "metrics": metrics,
        "ambiguous_terms": vocab.ambiguous,
        "dimensions": dimensions,
        "tables": tables,
        "relationships": [
            f"{r['from_dataset']}.({r['from_column']}) → {r['to_dataset']}.({r['to_column']})"
            for r in vocab.relationships
        ],
        "context": [_redact(c) for c in vocab.context],
        "conversation": [
            {"question": _redact(h.get("question", "")), "plan": h.get("plan")}
            for h in list(history)[-HISTORY_TURNS:]
        ],
    }


def decide(data: Mapping[str, Any]) -> Decision:
    """A model's answer as a :class:`Decision`; raises ``ValueError`` or ``InvalidPlan``."""
    action = data.get("action")
    language = str(data.get("language") or "en")[:10]
    if action == "plan":
        return Decision("plan", language, plan=parse_plan(data.get("plan") or {}), raw=dict(data))
    if action == "clarify":
        options = [
            str(o)[:200] for o in (data.get("options") or []) if isinstance(o, (str, int, float))
        ]
        return Decision(
            "clarify", language, question=str(data.get("question") or "")[:500], options=options[:10],
            raw=dict(data),
        )  # fmt: skip
    if action == "unsupported":
        return Decision(
            "unsupported", language, reason=str(data.get("reason") or "")[:1000], raw=dict(data)
        )
    raise ValueError(f"the model's answer has no valid action ({action!r})")


def ask(
    provider: Any, question: str, facts_: Mapping[str, Any], retry: Optional[Tuple[str, str]] = None
) -> Tuple[str, str]:
    """``(the model's text, model)``; *retry* is ``(earlier answer, what was wrong)``."""
    from ducta_server.ai.providers import ChatMessage

    messages = [
        ChatMessage("user", json.dumps({"facts": facts_, "question": question}, default=str))
    ]
    if retry:
        messages += [
            ChatMessage("assistant", retry[0]),
            ChatMessage(
                "user",
                f"That answer cannot be used: {retry[1]}. Answer again with one JSON object, "
                "using only names in the facts.",
            ),
        ]
    completion = provider.complete(SYSTEM, messages)
    if completion.truncated:
        raise ValueError("the model's answer was cut short")
    return completion.text, completion.model


def summarize(provider: Any, question: str, language: str, answer: Mapping[str, Any]) -> str:
    """The model's sentence answering *question* from the (aggregated) result."""
    from ducta_server.ai.providers import ChatMessage

    result = answer["result"]
    shown = {
        "question": _redact(question),
        "language": language,
        "period": answer.get("period"),
        "metrics": [{"name": m["name"], "unit": m.get("unit")} for m in answer["metrics"]],
        "filters": answer.get("filters"),
        "columns": [c["name"] for c in result["columns"]],
        "rows": result["rows"][:SUMMARY_ROWS],
        "row_count": result["row_count"],
    }
    completion = provider.complete(SUMMARY, [ChatMessage("user", json.dumps(shown, default=str))])
    return str(completion.text).strip()[:800]
