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

The AI tools stop at a pipeline an intent owns: it is changed through its intent.
"""

from __future__ import annotations

from pathlib import Path

from ducta_server.ai.errors import AIConfigError
from ducta_server.engine.compile import list_intents


def refuse_owned_pipeline(root: Path, pipeline: str) -> None:
    """Raise when *pipeline* was compiled from an intent (the AI tools that edit it stop here)."""
    if pipeline in list_intents(Path(root)):
        raise AIConfigError(
            f"Pipeline {pipeline} is compiled from intents/{pipeline}.intent.yaml, so it is "
            f"not edited directly: change the intent and run `ducta-server compile {pipeline}` "
            f"(add a rule there for a new check), or edit the code by hand and run "
            f"`ducta-server compile --verify {pipeline}`"
        )
