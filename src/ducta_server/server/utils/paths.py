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

A path a request names, kept inside the folder it must stay in.
"""

from __future__ import annotations

from pathlib import Path


def safe_path(base: Path, untrusted: str) -> Path:
    """Resolve untrusted relative to base and guard against path traversal."""
    resolved = (base / untrusted).resolve()
    try:
        resolved.relative_to(base.resolve())
    except ValueError as exc:
        raise ValueError(
            f"Path traversal detected: '{untrusted}' resolves outside workspace '{base}'"
        ) from exc
    return resolved
