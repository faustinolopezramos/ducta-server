"""
Copyright (C) 2024-2026 Faustino Lopez Ramos

This file is part of ducta.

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

What the query service refuses: :class:`ducta.gate.IOManagerError`, one class per
reason (an API maps each to its own status).
"""

from __future__ import annotations

from ducta.gate.exceptions import IOManagerError


class QueryError(IOManagerError):
    """A read the query service refused or stopped."""

    retryable = False

    def __init__(self, message: str = "") -> None:
        super().__init__(message)
        self.message = message


class DatasetNotFound(QueryError):
    """The catalog declares no such dataset, or it has no such column."""


class DatasetNotReadable(QueryError):
    """The dataset exists but cannot be read here (format, location, not written yet)."""


class QueryTooSlow(QueryError):
    """A query went over its time or memory limit and was stopped."""

    retryable = True
