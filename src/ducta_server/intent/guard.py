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

What a run does about a pipeline compiled from an intent: no model, one look.

Before the first node, the lock is compared with the project
(:func:`ducta_server.intent.lock.intent_state`). Code that no longer answers its intent
does not run in a protected environment and runs with a warning elsewhere. The
run's certificate gets a ``compiled_from`` block either way.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from loguru import logger

from ducta_server.intent.lock import (
    CODE_EDITED,
    INTENT_CHANGED,
    SOURCE_CHANGED,
    file_sha,
    intent_state,
    lock_for_pipeline,
)
from ducta_server.intent.spec import INTENT_SUFFIX, INTENTS_DIR

_WHY = {
    INTENT_CHANGED: "{name} was compiled from an older intent",
    SOURCE_CHANGED: "a source of {name} changed since it was compiled",
    CODE_EDITED: "the code of {name} changed since it was verified",
}


def project_root_of(context: Any) -> Optional[Path]:
    """The project a context was loaded from."""
    config_file = getattr(context, "_config_file_path", None)
    if isinstance(config_file, str) and config_file:
        return Path(config_file).parent
    workspace = getattr(context, "workspace_root", None)
    if isinstance(workspace, (str, Path)) and str(workspace):
        return Path(workspace)
    return None


def stale_message(
    name: str, state: str, details: list, env: str, protected: bool, step: str
) -> str:
    lines = [_WHY.get(state, "{name} does not match its lock").format(name=name) + "."]
    if details:
        lines.append("  since the lock: " + "; ".join(details))
    if protected:
        lines.append(
            f"  {env} is protected, so Ducta will not run code that no longer matches its intent."
        )
    if step:
        lines.append(f"  fix:  {step}")
    return "\n".join(lines)


def check_before_run(context: Any, pipeline: str, env: Optional[str]) -> Optional[Dict[str, Any]]:
    """What *pipeline* was compiled from, refusing a stale one where it matters.

    ``None`` for a pipeline no intent compiled: nothing changes for it.
    Raises :class:`~ducta.core.errors.ConfigurationError` (exit 2) when the code
    no longer answers its intent and *env* is protected.
    """
    root = project_root_of(context)
    if root is None:
        return None
    lock = lock_for_pipeline(root, pipeline)
    if lock is None:
        return None
    state = intent_state(root, pipeline)
    if not state.in_sync:
        from ducta_server.engine.protection import is_protected

        protected = is_protected(env, root)
        message = stale_message(
            pipeline, state.state, state.details, str(env), protected, state.next_step
        )
        if protected:
            from ducta.core.errors import ConfigurationError

            raise ConfigurationError(message)
        logger.warning(message)
    block: Dict[str, Any] = {
        "intent": f"{INTENTS_DIR}/{pipeline}{INTENT_SUFFIX}",
        "intent_sha256": lock.intent_sha256,
        "lock_sha256": lock.sha256(),
        "compiler": lock.compiler,
        "edited_by": lock.edited_by,
        "verified_before_apply": dict(lock.verified),
        "state": state.state,
        "code_matches_lock": all(file_sha(root / rel) == sha for rel, sha in lock.files.items()),
    }
    return block


def refuse_stale_chain(context: Any, pipelines: list, env: Optional[str]) -> None:
    """Before a chain's first step: refuse it when one of *pipelines* is a stale
    compiled intent and *env* is protected.

    Each step is checked again when it runs (:func:`check_before_run`); this only
    moves the refusal ahead, so a protected run does not write the upstream
    pipelines' data and then stop at the stale one. Elsewhere it does nothing:
    the step's own check warns.
    """
    root = project_root_of(context)
    if root is None:
        return
    stale = [p for p in pipelines if lock_for_pipeline(root, p) is not None]
    if not stale:
        return
    from ducta_server.engine.protection import is_protected

    if not is_protected(env, root):
        return
    for pipeline in stale:
        state = intent_state(root, pipeline)
        if not state.in_sync:
            from ducta.core.errors import ConfigurationError

            message = stale_message(
                pipeline, state.state, state.details, str(env), True, state.next_step
            )
            raise ConfigurationError(
                message + "\n  Nothing in the chain ran: the refusal comes before its first step."
            )


def check_run(
    context: Any,
    pipeline: str,
    env: Optional[str],
    *,
    node_name: Optional[str] = None,
    node_names: Optional[list] = None,
) -> None:
    """Before this platform launches *pipeline*: refuse stale compiled code in a protected
    environment, for it and for the upstream pipelines its chain would run; elsewhere,
    warn. Ducta itself does not look at intents.

    Raises :class:`~ducta.core.errors.ConfigurationError`; a fault of the check itself
    is logged and never blocks the run.
    """
    from ducta.core.errors import ConfigurationError

    try:
        chain = [pipeline]
        if not (node_name or node_names):
            from ducta.setting.dependency_inference import merge_pipeline_depends_on
            from ducta.setting.pipeline_dependency_resolver import PipelineDependencyResolver

            pipelines = getattr(context, "pipelines_config", {}) or {}
            depends = merge_pipeline_depends_on(
                pipelines, getattr(context, "nodes_config", {}) or {}
            )
            if depends.get(pipeline):
                chain = PipelineDependencyResolver.resolve_execution_chain(
                    pipeline, pipelines, depends
                )
                refuse_stale_chain(context, chain, env)
        for name in chain:
            check_before_run(context, name, env)
    except ConfigurationError:
        raise
    except Exception as e:  # noqa: BLE001 — a bug here must not block a pipeline
        logger.warning("Intent check skipped for pipeline '{}': {}", pipeline, e)


def check_project_run(
    root: Path, env: str, pipeline: str, *, node_names: Optional[list] = None
) -> None:
    """:func:`check_run` for a run launched as a command, from the project at *root*."""
    from ducta.setting.project.loader import load_project_v2

    try:
        context = load_project_v2(Path(root), env, allow_python_config=False)
    except Exception as e:  # noqa: BLE001 — the run itself reports a project that does not load
        logger.debug("Intent check skipped, the project does not load: {}", e)
        return
    check_run(context, pipeline, env, node_names=node_names)
