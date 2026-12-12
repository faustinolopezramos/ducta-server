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

What every specialist is (ADR 0006 §1): a name, what it reads and writes, and
``run(context) -> Result``. A specialist never calls another, never holds a database
connection, and reaches data and project files only through Ducta's public API. What it
returns is checked by code (:mod:`ducta_server.agents.audits`) before anyone sees it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol

from ducta_server.agents.ledger import Artifact


@dataclass
class Result:
    """What a specialist returns: an artifact body, or why it could not make one."""

    body: Optional[Dict[str, Any]] = None
    #: Questions only a person can answer (the goal waits for them).
    questions: List[str] = field(default_factory=list)
    #: The move ran but did not succeed (a failed run): the goal follows ``on_failure``.
    unsuccessful: bool = False
    summary: str = ""
    #: Code made this one, though the specialist may use a model: there is nothing a model
    #: wrote for the Director to review.
    by_code: bool = False


class MeteredProvider:
    """An :class:`~ducta_server.ai.providers.LLMProvider` that counts calls and tokens, and
    refuses once the goal's budget is spent."""

    def __init__(self, provider: Any, *, calls_left: int, tokens_left: int) -> None:
        self.provider = provider
        self.calls = 0
        self.tokens = 0
        self.calls_left = calls_left
        self.tokens_left = tokens_left
        self.model = getattr(getattr(provider, "config", None), "model", None)
        self.name = (
            getattr(getattr(provider, "config", None), "provider", None) or type(provider).__name__
        )

    def complete(self, system: str, messages: List[Any]) -> Any:
        from ducta_server.ai.errors import AIError

        if self.calls >= self.calls_left or self.tokens >= self.tokens_left:
            raise AIError("The goal's model budget is spent.")
        result = self.provider.complete(system, messages)
        self.calls += 1
        usage = getattr(result, "usage", {}) or {}
        self.tokens += int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
        return result

    def list_models(self) -> List[str]:
        return list(self.provider.list_models())

    def __getattr__(self, name: str) -> Any:
        return getattr(self.provider, name)


@dataclass
class Context:
    """What a specialist may use for one task."""

    project_root: Path
    env: str
    goal_id: str
    request: str
    #: The newest artifact of each kind the move needs.
    inputs: Dict[str, Artifact]
    #: Why earlier attempts were sent back (by code, the Director or a person).
    feedback: List[str] = field(default_factory=list)
    provider: Optional[MeteredProvider] = None
    person: Dict[str, Any] = field(default_factory=dict)
    #: Which attempt at the move this is (from 1), and how many there are.
    attempt: int = 1
    attempts: int = 3

    @property
    def last_attempt(self) -> bool:
        return self.attempt >= self.attempts

    def body(self, kind: str) -> Dict[str, Any]:
        artifact = self.inputs.get(kind)
        return dict(artifact.body) if artifact else {}

    def require_model(self) -> MeteredProvider:
        from ducta_server.ai.errors import AIConfigError

        if self.provider is None:
            raise AIConfigError(
                "This step needs a model: configure one with `ducta-server setup` or Settings → AI."
            )
        return self.provider


class Specialist(Protocol):
    name: str
    description: str
    #: Whether it calls a model (the runtime gives it one, metered).
    uses_model: bool

    def run(self, context: Context) -> Result: ...
