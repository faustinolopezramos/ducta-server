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

Run: how a project is run — its execution context and working directory, the
``ducta`` command for a child process, sample runs and reproductions, sweeps, the
quality phases, run progress on a console, exit codes and the engine's errors.

Part of :mod:`ducta_server.engine`, the engine adapter. Names resolve
on first use, so importing this module loads none of them.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

#: Public name → (module, attribute; None for the module itself).
_LAZY: Dict[str, Tuple[str, Optional[str]]] = {
    "engine_errors": ("ducta.core.errors", None),
    "load_project_context": ("ducta_server.projects.context", "load_project_context"),
    "normalize_execution_context_paths": (
        "ducta_server.projects.context",
        "normalize_execution_context_paths",
    ),
    "select_execution_cwd": ("ducta_server.projects.context", "select_execution_cwd"),
    "ducta_command": ("ducta_server.engine.cli_command", "ducta_command"),
    "pin_served_models": ("ducta.core.scratch", "pin_served_models"),
    "prepare_reproduction": ("ducta.core.scratch", "prepare_reproduction"),
    "redirect_writes": ("ducta.core.scratch", "redirect_writes"),
    "reproduction_window": ("ducta.core.scratch", "reproduction_window"),
    "SweepError": ("ducta.core.sweep", "SweepError"),
    "expand_sweep": ("ducta.core.sweep", "expand_sweep"),
    "new_sweep_id": ("ducta.core.sweep", "new_sweep_id"),
    "execution_id_var": ("ducta.core.execution_context", "execution_id_var"),
    "node_id_var": ("ducta.core.execution_context", "node_id_var"),
    "get_context_value": ("ducta.core.context_utils", "get_context_value"),
    "RETRAIN_ATTR": ("ducta.core.ledger", "RETRAIN_ATTR"),
    "RUN_ID_ATTR": ("ducta.core.ledger", "RUN_ID_ATTR"),
    "NODE_STATUS_RE": ("ducta.core.execution.node_status", "NODE_STATUS_RE"),
    "CoreSettings": ("ducta.core.settings", "CoreSettings"),
    "get_storage_backend": ("ducta.core.storage", "get_storage_backend"),
    "QualityReporter": ("ducta.check.engine", "QualityReporter"),
    "SanityPhaseRunner": ("ducta.check.engine", "SanityPhaseRunner"),
    "ValidationPhaseRunner": ("ducta.check.engine", "ValidationPhaseRunner"),
    "QualityService": ("ducta.check.service", "QualityService"),
    "QualityChecksFailed": ("ducta.check.core", "QualityChecksFailed"),
    "get_reporter": ("ducta.reporting", "get_reporter"),
    "set_reporter": ("ducta.reporting", "set_reporter"),
    "ConsoleReporter": ("ducta.console.ux.reporter", "ConsoleReporter"),
    "RichLoggerManager": ("ducta.console.ux.rich_logger", "RichLoggerManager"),
    "print_execution_header": ("ducta.console.ux.rich_logger", "print_execution_header"),
    "print_process_separator": ("ducta.console.ux.rich_logger", "print_process_separator"),
    "ExitCode": ("ducta.console.core", "ExitCode"),
    "LoggerManager": ("ducta.console.core", "LoggerManager"),
    "PipelineType": ("ducta.stream.constants", "PipelineType"),
    "detect_stack": ("ducta.runtime_check", "detect"),
    "stack_problems": ("ducta.runtime_check", "problems"),
    "reserve_env": ("ducta.reserved_env", "reserve"),
}

__all__ = [
    "ConsoleReporter",
    "CoreSettings",
    "ExitCode",
    "LoggerManager",
    "NODE_STATUS_RE",
    "PipelineType",
    "QualityChecksFailed",
    "QualityReporter",
    "QualityService",
    "RETRAIN_ATTR",
    "RUN_ID_ATTR",
    "RichLoggerManager",
    "SanityPhaseRunner",
    "SweepError",
    "ValidationPhaseRunner",
    "detect_stack",
    "ducta_command",
    "engine_errors",
    "execution_id_var",
    "expand_sweep",
    "get_context_value",
    "get_reporter",
    "get_storage_backend",
    "load_project_context",
    "new_sweep_id",
    "node_id_var",
    "normalize_execution_context_paths",
    "pin_served_models",
    "prepare_reproduction",
    "print_execution_header",
    "print_process_separator",
    "redirect_writes",
    "reproduction_window",
    "reserve_env",
    "select_execution_cwd",
    "set_reporter",
    "stack_problems",
]

if TYPE_CHECKING:  # what a type checker sees; at run time, :func:`__getattr__`
    from ducta.check.core import QualityChecksFailed
    from ducta.check.engine import QualityReporter, SanityPhaseRunner, ValidationPhaseRunner
    from ducta.check.service import QualityService
    from ducta.console.core import ExitCode, LoggerManager
    from ducta.console.ux.reporter import ConsoleReporter
    from ducta.console.ux.rich_logger import (
        RichLoggerManager,
        print_execution_header,
        print_process_separator,
    )
    from ducta.core import errors as engine_errors
    from ducta.core.context_utils import get_context_value
    from ducta.core.execution.node_status import NODE_STATUS_RE
    from ducta.core.execution_context import execution_id_var, node_id_var
    from ducta.core.ledger import RETRAIN_ATTR, RUN_ID_ATTR
    from ducta.core.scratch import (
        pin_served_models,
        prepare_reproduction,
        redirect_writes,
        reproduction_window,
    )
    from ducta.core.settings import CoreSettings
    from ducta.core.storage import get_storage_backend
    from ducta.core.sweep import SweepError, expand_sweep, new_sweep_id
    from ducta.reporting import get_reporter, set_reporter
    from ducta.reserved_env import reserve as reserve_env
    from ducta.runtime_check import detect as detect_stack
    from ducta.runtime_check import problems as stack_problems
    from ducta.stream.constants import PipelineType

    from ducta_server.engine.cli_command import ducta_command
    from ducta_server.projects.context import (
        load_project_context,
        normalize_execution_context_paths,
        select_execution_cwd,
    )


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
