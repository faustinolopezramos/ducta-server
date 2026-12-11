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
    "engine_errors": ("ducta", "engine_errors"),
    "load_project_context": ("ducta_server.projects.context", "load_project_context"),
    "normalize_execution_context_paths": (
        "ducta_server.projects.context",
        "normalize_execution_context_paths",
    ),
    "select_execution_cwd": ("ducta_server.projects.context", "select_execution_cwd"),
    "ducta_command": ("ducta_server.engine.cli_command", "ducta_command"),
    "pin_served_models": ("ducta", "pin_served_models"),
    "prepare_reproduction": ("ducta", "prepare_reproduction"),
    "redirect_writes": ("ducta", "redirect_writes"),
    "reproduction_window": ("ducta", "reproduction_window"),
    "SweepError": ("ducta", "SweepError"),
    "expand_sweep": ("ducta", "expand_sweep"),
    "new_sweep_id": ("ducta", "new_sweep_id"),
    "execution_id_var": ("ducta", "execution_id_var"),
    "node_id_var": ("ducta", "node_id_var"),
    "get_context_value": ("ducta", "get_context_value"),
    "RETRAIN_ATTR": ("ducta", "RETRAIN_ATTR"),
    "RUN_ID_ATTR": ("ducta", "RUN_ID_ATTR"),
    "NODE_STATUS_RE": ("ducta", "NODE_STATUS_RE"),
    "CoreSettings": ("ducta", "CoreSettings"),
    "get_storage_backend": ("ducta", "get_storage_backend"),
    "QualityReporter": ("ducta", "QualityReporter"),
    "SanityPhaseRunner": ("ducta", "SanityPhaseRunner"),
    "ValidationPhaseRunner": ("ducta", "ValidationPhaseRunner"),
    "QualityService": ("ducta", "QualityService"),
    "QualityChecksFailed": ("ducta", "QualityChecksFailed"),
    "get_reporter": ("ducta", "get_reporter"),
    "set_reporter": ("ducta", "set_reporter"),
    "ConsoleReporter": ("ducta", "ConsoleReporter"),
    "RichLoggerManager": ("ducta", "RichLoggerManager"),
    "print_execution_header": ("ducta", "print_execution_header"),
    "print_process_separator": ("ducta", "print_process_separator"),
    "ExitCode": ("ducta", "ExitCode"),
    "LoggerManager": ("ducta", "LoggerManager"),
    "PipelineType": ("ducta", "PipelineType"),
    "detect_stack": ("ducta", "detect_stack"),
    "stack_problems": ("ducta", "stack_problems"),
    "reserve_env": ("ducta", "reserve_env"),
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
    from ducta import (
        NODE_STATUS_RE,
        RETRAIN_ATTR,
        RUN_ID_ATTR,
        ConsoleReporter,
        CoreSettings,
        ExitCode,
        LoggerManager,
        PipelineType,
        QualityChecksFailed,
        QualityReporter,
        QualityService,
        RichLoggerManager,
        SanityPhaseRunner,
        SweepError,
        ValidationPhaseRunner,
        detect_stack,
        engine_errors,
        execution_id_var,
        expand_sweep,
        get_context_value,
        get_reporter,
        get_storage_backend,
        new_sweep_id,
        node_id_var,
        pin_served_models,
        prepare_reproduction,
        print_execution_header,
        print_process_separator,
        redirect_writes,
        reproduction_window,
        reserve_env,
        set_reporter,
        stack_problems,
    )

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
