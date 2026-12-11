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

DUCTA's agent system (ADR 0006): specialists, one per task of the Horizon 1 journey; the
Director, the parent agent that chooses and reviews; and the runtime underneath them —
code that enforces allowed moves, permissions, the audit by code, gates only a person
passes, budgets, and an append-only task ledger.
"""

from ducta_server.agents.director import Director
from ducta_server.agents.journey import GATES, MOVES, allowed
from ducta_server.agents.ledger import Budget, Goal, MemoryLedger
from ducta_server.agents.runtime import AgentError, Runtime
from ducta_server.agents.specialists import SPECIALISTS, register

__all__ = [
    "GATES",
    "MOVES",
    "SPECIALISTS",
    "AgentError",
    "Budget",
    "Director",
    "Goal",
    "MemoryLedger",
    "Runtime",
    "allowed",
    "register",
]
