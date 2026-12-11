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

The HTTP status each kind of Ducta error is answered with. HTTP is the platform's: Ducta's
errors carry what they are (their class, ``error_code``, ``exit_code``, ``retryable``)
and this table says how the API answers them. A class not listed takes its nearest
listed base; the platform's own errors (``ducta_server.ai.errors``…) declare
``http_status`` themselves.
"""

from __future__ import annotations

from typing import Dict, Type


def _table() -> Dict[Type[BaseException], int]:
    from ducta import FileNotReadable, LandError, SourceUnreachable, StageError

    from ducta_server.data.query.errors import (
        DatasetNotFound,
        DatasetNotReadable,
        QueryError,
        QueryTooSlow,
    )
    from ducta_server.data.sql_select import SQLForbidden, SQLRefused
    from ducta_server.engine.edit import store_errors as store
    from ducta_server.engine.run import engine_errors as core
    from ducta_server.trust.certification import CertificationError

    return {
        # ducta.core: configuration 400 (an unknown pipeline or node 404), a run 500
        # (locked 409), data that failed its checks 422.
        core.DuctaError: 500,
        core.ConfigurationError: 400,
        core.PipelineNotFoundError: 404,
        core.NodeNotFoundError: 404,
        core.ExecutionError: 500,
        core.PipelineLockedError: 409,
        core.DataError: 422,
        # the project store
        store.StoreError: 500,
        store.ValidationError: 400,
        store.NotFoundError: 404,
        store.ConflictError: 409,
        # stages, landing, the query service, SQL policy, certification
        StageError: 400,
        LandError: 400,
        FileNotReadable: 415,
        SourceUnreachable: 400,
        QueryError: 422,
        DatasetNotFound: 404,
        DatasetNotReadable: 422,
        QueryTooSlow: 504,
        SQLRefused: 400,
        SQLForbidden: 403,
        CertificationError: 409,
    }


_TABLE: Dict[Type[BaseException], int] = {}


def http_status(error: BaseException, default: int = 500) -> int:
    """The status *error* is answered with: its own ``http_status`` (the platform's
    errors), else the nearest class in the table, else ``status``, else *default*."""
    for klass in type(error).__mro__:
        if "http_status" in klass.__dict__ and klass.__module__.startswith("ducta_server"):
            return int(klass.__dict__["http_status"])
    if not _TABLE:
        _TABLE.update(_table())
    for klass in type(error).__mro__:
        if klass in _TABLE:
            return _TABLE[klass]
    status = getattr(error, "status", None)
    return int(status) if isinstance(status, int) and status else default
