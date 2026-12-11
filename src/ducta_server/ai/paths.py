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

Where the AI layer keeps its state in a project: ``<project>/.ducta/ai/<parts…>``
(drafts, reviews, explanations, agent state, jobs), below Ducta's state folder.
"""

from __future__ import annotations

from pathlib import Path
from typing import Union

from ducta import state


def ai_dir(project_root: Union[str, Path], *parts: str) -> Path:
    """``<project>/.ducta/ai/<parts…>``."""
    return state.under(project_root, "ai", *parts)
