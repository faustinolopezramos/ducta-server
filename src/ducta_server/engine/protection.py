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

Protected environments: where running takes the ``pipeline.execute.protected``
permission, and where Sentinel and the intent guard hold back.

A project lists its own (``server.protected_environments`` in ``ducta.yaml``, validated
by :mod:`ducta_server.project_sections`); whoever runs the server sets a floor no project
can lower. This policy
used to live in Ducta (``ducta.setting.governance``), which never applied it: the engine
runs wherever its caller says.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable, List, Optional

from loguru import logger  # type: ignore

DEFAULT_PROTECTED = ("prod", "production")

#: The environments protected whatever a project says, as a comma-separated list. Set by
#: whoever runs the server (a project file is edited by the people the protection is
#: for: a developer wrote `protected_environments: []` and ran in prod). Unset means
#: ``prod,production``; set to an empty value, only the projects' own lists count.
FLOOR_ENV = "DUCTA_PROTECTED_ENVIRONMENTS"


def floor_environments() -> List[str]:
    """The environments :data:`FLOOR_ENV` protects for every project."""
    raw = os.environ.get(FLOOR_ENV)
    if raw is None:
        return list(DEFAULT_PROTECTED)
    return [e.strip() for e in raw.split(",") if e.strip()]


def protected_environments(project_root: Optional[Path]) -> List[str]:
    """The floor (:data:`FLOOR_ENV`) plus the project's own protected environments.

    A project can add environments, never take one of the floor's away. When the project
    cannot be read, its part is the defaults, and the log says so: an environment only
    that project protected (a ``staging``) is unprotected until it is fixed.
    """
    own: List[str] = list(DEFAULT_PROTECTED)
    if project_root is not None:
        try:
            from ducta import validate_project

            from ducta_server.project_sections import sections_of

            project = validate_project(Path(project_root))
            own = list(sections_of(project).protected_environments)
        except Exception as e:  # noqa: BLE001 — a broken project is still guarded by the defaults
            logger.warning(
                "Could not read the protected environments of {} ({}): only {} and the "
                "defaults ({}) are protected until it loads again",
                project_root,
                type(e).__name__,
                FLOOR_ENV,
                ", ".join(DEFAULT_PROTECTED),
            )
            own = list(DEFAULT_PROTECTED)
    return with_floor(own)


def with_floor(own: List[str]) -> List[str]:
    """*own* with the floor's environments added (order kept, no repeats)."""
    return list(dict.fromkeys([*floor_environments(), *own]))


def canonical_environment(env: str) -> str:
    """*env* as the configuration reads it: lower case, aliases mapped (``PROD``,
    ``Production`` → ``prod``)."""
    from ducta import normalize_environment

    return normalize_environment(str(env)) or str(env).strip().lower()


def _names(env: str) -> set[str]:
    """The environment blocks the configuration applies to *env*: its own and, for
    ``sandbox_<dev>``, ``sandbox``'s."""
    from ducta import get_base_environment

    name = canonical_environment(env)
    return {name, get_base_environment(name)}


def is_protected(
    env: Optional[str],
    project_root: Optional[Path] = None,
    protected: Optional[Iterable[str]] = None,
) -> bool:
    """Whether *env* is a protected environment, compared as the configuration reads it.

    A plain ``env in protected_environments(...)`` let ``PROD`` through while the
    configuration applied the ``prod`` block to it: a developer ran with prod's settings
    and read prod's rows. *protected* defaults to :func:`protected_environments`.
    """
    if not env:
        return False
    names = protected if protected is not None else protected_environments(project_root)
    return bool(_names(env) & {canonical_environment(p) for p in names if p})
