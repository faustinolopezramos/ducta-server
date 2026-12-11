"""
Copyright (C) 2024-2026 Faustino Lopez Ramos

This file is part of ducta.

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

Compile: intents (their spec, lock and rendering into pipelines and code) and a
project's unsaved changes checked as Ducta would load them. Declarative stages are in
Ducta's top-level API (``ducta.compile_stages``…).

Part of :mod:`ducta_server.engine`, the engine adapter. Names resolve
on first use, so importing this module loads none of them.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

#: Public name → (module, attribute; None for the module itself).
_LAZY: Dict[str, Tuple[str, Optional[str]]] = {
    "validate_predicate": ("ducta.gate.sql", "validate_predicate"),
    "INTENTS_DIR": ("ducta_server.intent.spec", "INTENTS_DIR"),
    "INTENT_SUFFIX": ("ducta_server.intent.spec", "INTENT_SUFFIX"),
    "Intent": ("ducta_server.intent.spec", "Intent"),
    "intent_path": ("ducta_server.intent.spec", "intent_path"),
    "intent_producers": ("ducta_server.intent.spec", "intent_producers"),
    "intent_type_of": ("ducta_server.intent.spec", "intent_type_of"),
    "list_intents": ("ducta_server.intent.spec", "list_intents"),
    "load_intent": ("ducta_server.intent.spec", "load_intent"),
    "parse_intent": ("ducta_server.intent.spec", "parse_intent"),
    "project_problems": ("ducta_server.intent.spec", "project_problems"),
    "valid_name": ("ducta_server.intent.spec", "valid_name"),
    "build_lock": ("ducta_server.intent.lock", "build_lock"),
    "intent_state": ("ducta_server.intent.lock", "intent_state"),
    "owned_paths": ("ducta_server.intent.lock", "owned_paths"),
    "owner_message": ("ducta_server.intent.lock", "owner_message"),
    "project_states": ("ducta_server.intent.lock", "project_states"),
    "read_lock": ("ducta_server.intent.lock", "read_lock"),
    "relock_after_verify": ("ducta_server.intent.lock", "relock_after_verify"),
    "write_lock": ("ducta_server.intent.lock", "write_lock"),
    "module_rel": ("ducta_server.intent.render", "module_rel"),
    "owned_files": ("ducta_server.intent.render", "owned_files"),
    "refresh_pipeline": ("ducta_server.intent.render", "refresh_pipeline"),
    "render": ("ducta_server.intent.render", "render"),
    "signature": ("ducta_server.intent.render", "signature"),
    "with_header": ("ducta_server.intent.render", "with_header"),
    "with_registration": ("ducta_server.intent.render", "with_registration"),
    "validate_draft": ("ducta_server.projects.store.draft_validation", "validate_draft"),
    "print_verify_result": ("ducta_server.intent.commands", "print_result"),
}

__all__ = [
    "validate_predicate",
    "INTENTS_DIR",
    "INTENT_SUFFIX",
    "Intent",
    "build_lock",
    "intent_path",
    "intent_producers",
    "intent_state",
    "intent_type_of",
    "list_intents",
    "load_intent",
    "module_rel",
    "owned_files",
    "owned_paths",
    "owner_message",
    "parse_intent",
    "print_verify_result",
    "project_problems",
    "project_states",
    "read_lock",
    "refresh_pipeline",
    "relock_after_verify",
    "render",
    "signature",
    "valid_name",
    "validate_draft",
    "with_header",
    "with_registration",
    "write_lock",
]

if TYPE_CHECKING:  # what a type checker sees; at run time, :func:`__getattr__`
    from ducta.gate.sql import validate_predicate

    from ducta_server.intent.commands import print_result as print_verify_result
    from ducta_server.intent.lock import (
        build_lock,
        intent_state,
        owned_paths,
        owner_message,
        project_states,
        read_lock,
        relock_after_verify,
        write_lock,
    )
    from ducta_server.intent.render import (
        module_rel,
        owned_files,
        refresh_pipeline,
        render,
        signature,
        with_header,
        with_registration,
    )
    from ducta_server.intent.spec import (
        INTENT_SUFFIX,
        INTENTS_DIR,
        Intent,
        intent_path,
        intent_producers,
        intent_type_of,
        list_intents,
        load_intent,
        parse_intent,
        project_problems,
        valid_name,
    )
    from ducta_server.projects.store.draft_validation import validate_draft


def __getattr__(name: str) -> Any:
    try:
        module, attr = _LAZY[name]
    except KeyError:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None
    value = importlib.import_module(module)
    # Not cached: each import reads the name where it lives, as importing it from there
    # would (a name patched there, in a test, is the one returned).
    return value if attr is None else getattr(value, attr)


def __dir__() -> List[str]:
    return sorted(set(globals()) | set(_LAZY))
