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

The safe-query contract's SQL check (ADR 0002 §2) is Ducta's: the allowlist policy of
:func:`ducta_server.data.sql_select.validate_select`, next to the denylist that checks pipeline SQL. This module
only turns Ducta's refusals into the analyst's errors, which carry HTTP statuses.
"""

from __future__ import annotations

from typing import Mapping, Set

from ducta_server.analyst.errors import Forbidden, Refused
from ducta_server.data.sql_select import (
    ALLOWED_FUNCTIONS,
    DIALECT,
    MAX_JOINS,
    SQLForbidden,
    SQLRefused,
    Validated,
    validate_select,
)

__all__ = ["ALLOWED_FUNCTIONS", "DIALECT", "MAX_JOINS", "Validated", "validate"]


def validate(
    sql: str,
    tables: Mapping[str, Set[str]],
    *,
    pii: Mapping[str, Set[str]] | None = None,
    can_read_pii: bool = False,
    max_rows: int = 1000,
    labels: Mapping[str, str] | None = None,
) -> Validated:
    """:func:`ducta_server.data.sql_select.validate_select`; raises :class:`Refused`, or :class:`Forbidden` for
    personal data, with the first reason."""
    try:
        return validate_select(
            sql, tables, pii=pii, can_read_pii=can_read_pii, max_rows=max_rows, labels=labels
        )
    except SQLForbidden as e:
        raise Forbidden(e.message) from e
    except SQLRefused as e:
        raise Refused(e.message) from e
