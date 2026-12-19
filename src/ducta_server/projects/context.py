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

A project's execution context as the server runs it: Ducta's context for an
environment (:func:`load_project_context`), stamped with the workspace it was loaded
from. Its relative paths are the project root's, as for ``ducta run``: a run works in the
root, and ``ducta.absolute_paths`` makes them absolute for Spark.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def load_project_context(path: Path, env: str) -> Any:
    """The Context of the project at (or owning) *path* for *env*, as server runs
    load it: never importing Python from configuration (``allow_python_config=False``),
    and stamped with the workspace it belongs to (see :func:`stamp_context`).
    """
    from ducta import find_project_root, load_project_v2

    from ducta_server.projects.store.errors import ValidationError, WorkspaceNotFoundError
    from ducta_server.projects.workspace import normalize_workspace_path

    original = Path(path).resolve()
    workspace = normalize_workspace_path(original)
    if not workspace.is_dir():
        raise WorkspaceNotFoundError(
            f"Directory not found: {workspace}", detail={"path": str(workspace)}
        )
    candidates = [original, workspace] if original != workspace else [workspace]
    project_root = next(
        (found for found in map(find_project_root, candidates) if found is not None), None
    )
    if project_root is None:
        from ducta import other_format

        target = candidates[0]
        raise ValidationError(
            other_format(target) or f"No Ducta project (ducta.yaml, version 2) in {target}"
        )
    ctx = load_project_v2(project_root, env, allow_python_config=False)
    stamp_context(ctx, workspace, env)
    return ctx


def stamp_context(ctx: Any, workspace: Path, env: str) -> None:
    """Record on *ctx* the workspace it was loaded from."""
    for attr, value in (
        ("workspace_root", workspace),
        ("source_path", workspace),
    ):
        try:
            setattr(ctx, attr, value)
        except Exception:  # noqa: BLE001 — a context that refuses an attribute keeps its own
            pass
