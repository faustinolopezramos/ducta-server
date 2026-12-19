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

Unsaved edits checked as Ducta would load them (:func:`validate_draft`): the project with
the drafted files applied on a scratch copy, then the configuration in every environment,
what ``ducta check`` finds beyond loading (:func:`preflight_problems`; Ducta's static
preflight reads each node's ``run:`` function from its source file, never importing it,
with the same rules as a run). The web app's Problems panel and every AI draft use the
same check.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Dict, List

from ducta import ConfigProblem as Problem
from ducta import ProjectConfigError, parse_problems, state, validate_project

from ducta_server.projects.store.store import V2ProjectStore

_SKIP = {
    ".git",
    state.DIR_NAME,
    ".venv",
    "venv",
    "site-packages",
    "data",
    "logs",
    "models",
    "lib",
    "node_modules",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
}


#: Problems of a node's function (Ducta's preflight reads it from its file).
_CODE_PROBLEMS = {"function_not_found", "input_not_a_parameter", "parameter_not_given"}


def _copy_project(root: Path, dest: Path) -> None:
    shutil.copytree(
        root,
        dest,
        ignore=lambda _d, names: [n for n in names if n in _SKIP],
        dirs_exist_ok=True,
    )


def config_problems(root: Path) -> List[Problem]:
    try:
        project = validate_project(root)
        for env in project.project.environments:
            validate_project(root, env)
    except ProjectConfigError as e:
        return parse_problems(e.problems, source="config")
    return []


def _governance(store: V2ProjectStore) -> List[Problem]:
    """Missing owners and contracts, pointed at the pipeline file or catalog entry."""
    from ducta import governance_problems

    try:
        project = store.project()
    except Exception:  # noqa: BLE001 — config problems were already reported
        return []
    out = governance_problems(project)
    root = store.root
    for p in out:
        if p.pipeline:
            path = store.pipeline_path(p.pipeline)
            p.file = path.relative_to(root).as_posix() if path.exists() else None
    return out


def _wiring(store: V2ProjectStore) -> List[Problem]:
    """Connections that load but read nothing (a dataset no node writes...)."""
    from ducta import quality_problems, wiring_problems

    try:
        project = store.project()
        return wiring_problems(project) + quality_problems(project)
    except Exception:  # noqa: BLE001 — config problems were already reported
        return []


def preflight_problems(store: V2ProjectStore) -> List[Problem]:
    """What ``ducta check`` finds beyond loading — read from the files only.

    The same preflight the CLI runs, in its static mode: no project module is
    imported and no registry is asked (Ducta checks the functions from their
    syntax tree). Run in the base configuration and in
    every declared environment, since an override can break one of them only;
    a problem found in several is reported once.
    """
    from ducta import load_project_context, validate_all_pipelines

    root = store.root
    try:
        envs = ["base", *validate_project(root).project.environments]
    except Exception:  # noqa: BLE001 — config problems were already reported
        return []
    out: List[Problem] = []
    seen: set = set()
    for env in envs:
        try:
            _, ctx = load_project_context(root, env, allow_python_config=False)
            reports = validate_all_pipelines(ctx, static=True, root=root)
        except ProjectConfigError as e:
            # Valid files that still do not make a runnable project (a pipeline with no
            # nodes): said, not skipped in silence.
            for problem in parse_problems(e.problems, source="preflight"):
                if (problem.severity, None, problem.message) not in seen:
                    seen.add((problem.severity, None, problem.message))
                    out.append(problem)
            continue
        except Exception:  # noqa: BLE001 — a project that does not load is reported elsewhere
            continue
        for pipeline, report in reports.items():
            for problem in parse_problems(report.errors, report.warnings, source="preflight"):
                key = (problem.severity, pipeline, problem.message)
                if key in seen:
                    continue
                seen.add(key)
                # A path in a message names the scratch copy, not the project.
                problem.message = problem.message.replace(f"{root}/", "")
                problem.pipeline = problem.pipeline or pipeline
                if problem.code in _CODE_PROBLEMS:
                    problem.source = "code"  # the editor opens the node's function
                if not problem.file:
                    path = store.pipeline_path(pipeline)
                    problem.file = path.relative_to(root).as_posix() if path.exists() else None
                out.append(problem)
    return out


def validate_draft(store: V2ProjectStore, drafts: Dict[str, str]) -> List[Problem]:
    """Problems of the project with *drafts* (project-relative path → text) applied."""
    root = store.root.resolve()
    with tempfile.TemporaryDirectory(prefix="ducta-draft-") as tmp:
        scratch = Path(tmp) / "project"
        _copy_project(root, scratch)
        for rel, text in drafts.items():
            target = (scratch / rel).resolve()
            if scratch.resolve() not in target.parents:
                raise ValueError(f"'{rel}' is outside the project")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        problems = config_problems(scratch)
        if not any(p.severity == "error" for p in problems):
            draft_store = V2ProjectStore.detect(scratch)
            if draft_store is not None:
                problems += preflight_problems(draft_store)
                problems += _governance(draft_store)
                problems += _wiring(draft_store)
        return problems
