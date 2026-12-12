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

The Director (ADR 0006 §2): the parent agent. It chooses which specialist acts next
among the moves the journey allows, and reviews each result against the goal before the
goal goes on. Its review is advisory: the audit by code has already passed, and only a
person passes a gate. Without a model it follows the journey's order and accepts what
code accepted, so it is an improvement, never a single point of failure.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from ducta_server.agents.journey import Move

REVIEW_SYSTEM = """\
You are the Director of DUCTA's agents. A specialist finished ONE step of a longer journey
towards a person's goal; later steps build and run the rest. Code has already checked the
result is valid. Judge only whether this result does what THIS step is for and does not
contradict the goal. Never reject a step for lacking what a later step produces.
Answer ONE JSON object: {"ok": true|false, "reasons": ["what is wrong in this step, said
so the specialist can fix it"]}. Say ok unless something clearly contradicts the goal.
"""

CHOOSE_SYSTEM = """\
You are the Director of DUCTA's agents. Choose which of the allowed moves serves the
person's goal next. Answer ONE JSON object: {"move": "<name>", "why": "..."}.
"""


class Director:
    """Chooses and reviews; with a model when one is given, by the journey's rules otherwise."""

    def __init__(self, provider: Optional[Any] = None) -> None:
        self.provider = provider

    @property
    def mode(self) -> str:
        return "model" if self.provider is not None else "rules"

    def _ask(self, system: str, prompt: str) -> Dict[str, Any]:
        from ducta_server.agents.specialists import _json_from
        from ducta_server.ai.providers import ChatMessage

        text = self.provider.complete(system, [ChatMessage("user", prompt)]).text  # type: ignore[union-attr]
        return _json_from(str(text))

    def choose(self, goal: Any, moves: List[Move]) -> Move:
        if len(moves) == 1 or self.provider is None:
            return moves[0]
        prompt = f"Goal: {goal.request}\nState: {goal.state}\nAllowed moves:\n" + "\n".join(
            f"- {m.name}: {m.specialist} → {m.produces}" for m in moves
        )
        try:
            name = self._ask(CHOOSE_SYSTEM, prompt).get("move")
        except Exception:  # noqa: BLE001 — a bad answer falls back to the journey's order
            return moves[0]
        return next((m for m in moves if m.name == name), moves[0])

    def review(self, goal: Any, move: Move, body: Dict[str, Any]) -> Dict[str, Any]:
        if self.provider is None:
            return {"ok": True, "reasons": [], "by": "rules"}
        purpose = f"\nThis step is for: {move.purpose}" if move.purpose else ""
        prompt = (
            f"Goal: {goal.request}\nStep: {move.name} by {move.specialist}, producing "
            f"{move.produces}.{purpose}\nResult:\n{json.dumps(body, default=str)[:12000]}"
        )
        try:
            answer = self._ask(REVIEW_SYSTEM, prompt)
        except Exception as e:  # noqa: BLE001 — advisory: an unreadable review does not block
            return {"ok": True, "reasons": [f"the review could not be read: {e}"], "by": "model"}
        reasons = [str(r) for r in answer.get("reasons") or []]
        return {"ok": bool(answer.get("ok", True)), "reasons": reasons, "by": "model"}
