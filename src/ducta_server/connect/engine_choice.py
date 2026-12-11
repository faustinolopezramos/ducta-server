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

When CONNECT applies Ducta's engine advice (ADR 0003 §7). What a project *can* run on is
Ducta's to say (:func:`ducta.advise_engine`, :func:`ducta.set_engine`): this module only
holds the platform's rule for acting on it.

:func:`apply_if_new` sets ``settings.engine: pandas`` only on a project that has **no
pipelines yet** and no engine chosen, when Ducta advises pandas and pandas is installed:
a node function written for Spark DataFrames would break on pandas, so a project with
pipelines is advised, never switched.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from ducta_server.connect.errors import ConnectError


def recommend(project_root: Path) -> Dict[str, Any]:
    """Ducta's advice for *project_root* (see :func:`ducta.advise_engine`)."""
    from ducta_server.projects.store.engine import advise_engine

    try:
        return advise_engine(Path(project_root))
    except ValueError as e:
        raise ConnectError(str(e), status=404) from e


def set_engine(project_root: Path, engine: str) -> Dict[str, Any]:
    """Choose the project's engine through Ducta (see :func:`ducta.set_engine`)."""
    from ducta_server.projects.store.engine import set_engine as ducta_set_engine

    try:
        return ducta_set_engine(Path(project_root), engine)
    except ValueError as e:
        raise ConnectError(str(e)) from e


def apply_if_new(project_root: Path) -> Optional[str]:
    """Choose pandas for a project with no pipelines and no engine yet, when it fits.

    Returns the engine written, or ``None`` when nothing changed.
    """
    advice = recommend(project_root)
    if advice["chosen_explicitly"] or advice["has_pipelines"]:
        return None
    if advice["recommended"] != "pandas" or not advice["ready"]["pandas"]:
        return None
    set_engine(project_root, "pandas")
    return "pandas"
