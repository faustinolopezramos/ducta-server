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

The audit by code (ADR 0006 §2, authoritative): every artifact a specialist returns is
checked here before the Director or a person sees it. A stage plan, for example, is
compiled by Ducta over the real columns of its inputs and proved against the intent's
examples (:func:`ducta_server.intent.verify.verify_plan`). What fails goes back to the specialist with the
reasons; it never reaches a gate.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List

from ducta_server.agents import engine_access


def _source_facts(root: Path, env: str, body: Dict[str, Any], inputs: Dict[str, Any]) -> List[str]:
    return [] if body.get("datasets") else ["no source dataset was read"]


def _intent(root: Path, env: str, body: Dict[str, Any], inputs: Dict[str, Any]) -> List[str]:
    problems = []
    if not body.get("files"):
        problems.append("the draft holds no intent file")
    if not body.get("ok"):
        blocking = [
            p.get("message", str(p))
            for p in body.get("problems") or []
            if p.get("severity", "error") == "error"
        ]
        problems += blocking[:10] or ["the intent draft did not validate"]
    return problems


def _blueprint(root: Path, env: str, body: Dict[str, Any], inputs: Dict[str, Any]) -> List[str]:
    if not body.get("ok"):
        # The reasons, so the next attempt can fix them (a bare "did not validate" cannot).
        return list(body.get("problems") or []) or ["the design did not validate"]
    if not (body.get("blueprint") or {}).get("pipelines"):
        return ["the design has no pipeline"]
    return []


def _stage_plan(root: Path, env: str, body: Dict[str, Any], inputs: Dict[str, Any]) -> List[str]:
    if body.get("invalid"):
        return [str(body["invalid"])]
    if not engine_access.all_nodes(body):
        return ["the plan has no node"]
    facts = (inputs.get("source_facts") or {}).get("datasets") or {}
    columns = {name: [c["name"] for c in d.get("columns", [])] for name, d in facts.items()}
    columns = engine_access.with_read_datasets(root, env, body, columns)
    problems, _known = engine_access.check_plan(root, env, body, columns)
    if problems:
        return problems
    intent = _intent_from(inputs.get("intent") or {})
    if intent is not None:
        from ducta_server.intent.verify import difference, verify_plan

        if intent.examples:
            result = verify_plan(intent, engine_access.all_nodes(body))
            problems += result.static_errors
            for ex in result.examples:
                if not ex.ok:
                    problems.append(f"example '{ex.name}': {difference(intent, ex)}")
        written = {
            d for n in engine_access.all_nodes(body).values() for d in n.get("outputs") or []
        }
        if intent.produces not in written:
            problems.append(f"no node writes {intent.produces}, which the intent produces")
    return problems


def _intent_from(body: Dict[str, Any]) -> Any:
    import yaml

    from ducta_server.engine.compile import parse_intent

    for path, text in (body.get("files") or {}).items():
        name = Path(path).name.replace(".intent.yaml", "")
        intent, _ = parse_intent(name, yaml.safe_load(text))
        if intent is not None:
            return intent
    return None


def _review(root: Path, env: str, body: Dict[str, Any], inputs: Dict[str, Any]) -> List[str]:
    return [] if body.get("cards") else ["the review describes no node"]


def _any(root: Path, env: str, body: Dict[str, Any], inputs: Dict[str, Any]) -> List[str]:
    return [] if isinstance(body, dict) else ["the result is not a record"]


AUDITS: Dict[str, Callable[[Path, str, Dict[str, Any], Dict[str, Any]], List[str]]] = {
    "source_facts": _source_facts,
    "intent": _intent,
    "blueprint": _blueprint,
    "stage_plan": _stage_plan,
    "review": _review,
    "run_report": _any,
    "diagnosis": _any,
    "validation_report": _any,
}


def audit(
    kind: str, root: Path, env: str, body: Dict[str, Any], inputs: Dict[str, Any]
) -> List[str]:
    """The problems of an artifact of *kind* (empty: it may go on)."""
    check = AUDITS.get(kind, _any)
    try:
        return check(root, env, body, inputs)
    except Exception as e:  # noqa: BLE001 — a check that cannot run is a refusal, said
        return [f"the {kind} could not be checked: {type(e).__name__}: {str(e)[:300]}"]
