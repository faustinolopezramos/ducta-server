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

Is Ducta, the engine, installed, and one this server runs on?

ducta-server is a project of its own: Ducta is a dependency it installs (``pip install
ducta-server`` brings ``ducta``), reached only through its public API, ``import ducta``.
A missing or mismatched Ducta otherwise shows up as an ``ImportError`` from deep inside
the first run; :func:`check_ducta` says so up front, with the command that fixes it.
It imports only ``ducta`` itself, which loads none of the engine.
"""

from __future__ import annotations

import importlib.util
import re
from importlib.metadata import PackageNotFoundError, version
from typing import List, Optional, Tuple

#: The Ducta minor release this server runs on: pyproject.toml's ``ducta = "~0.4.0"``.
DUCTA_SERIES: Tuple[int, int] = (0, 4)

INSTALL_HINT = "pip install 'ducta~={}.{}.0'".format(*DUCTA_SERIES)

#: Public names this server needs that Ducta 0.4 releases before them did not export: a
#: Ducta without them is one ducta-server cannot run on.
REQUIRED_NAMES: Tuple[str, ...] = (
    "find_project_root",
    "load_project_context",
    "validate_pipeline",
    "certificate_dir",
    "ModelRegistry",
)


class DuctaNotAvailable(RuntimeError):
    """Ducta is not installed, or not a release this server runs on."""


def _series(text: str) -> Optional[Tuple[int, int]]:
    match = re.match(r"(\d+)\.(\d+)", text)
    return (int(match.group(1)), int(match.group(2))) if match else None


def _installed_version() -> Optional[str]:
    try:
        return version("ducta")
    except PackageNotFoundError:
        # On the path without package metadata (a source checkout on PYTHONPATH): the
        # version cannot be told, its public names below still can.
        return None


def _missing_names() -> List[str]:
    import ducta

    public = set(getattr(ducta, "__all__", ()))
    return [name for name in REQUIRED_NAMES if name not in public]


def check_ducta() -> str:
    """Return the installed Ducta's version (``"unknown"`` from a bare source tree).

    Raises :class:`DuctaNotAvailable` when Ducta is not installed, is of another minor
    release than :data:`DUCTA_SERIES`, or lacks names this server needs in its public API.
    """
    if importlib.util.find_spec("ducta") is None:
        raise DuctaNotAvailable(
            f"Ducta, the pipeline engine ducta-server runs on, is not installed: {INSTALL_HINT}"
        )
    installed = _installed_version()
    series = _series(installed) if installed else None
    if series is not None and series != DUCTA_SERIES:
        raise DuctaNotAvailable(
            f"ducta-server runs on Ducta {DUCTA_SERIES[0]}.{DUCTA_SERIES[1]}.x, and Ducta "
            f"{installed} is installed: {INSTALL_HINT}"
        )
    missing = _missing_names()
    if missing:
        raise DuctaNotAvailable(
            f"The installed Ducta ({installed or 'unknown version'}) does not export "
            f"{', '.join(missing)}, which ducta-server needs: {INSTALL_HINT}"
        )
    return installed or "unknown"
