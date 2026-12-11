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

What UNDERSTAND refuses or cannot do, said for the person who asked.
"""

from __future__ import annotations


class UnderstandError(Exception):
    """A request UNDERSTAND refuses; ``status`` is the HTTP status it maps to."""

    status = 400

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        if status is not None:
            self.status = status


class NotReadable(UnderstandError):
    """The dataset exists but cannot be read here (format, location, not written yet)."""

    status = 422


class NotFound(UnderstandError):
    status = 404


class Conflict(UnderstandError):
    """The change contradicts the state it applies to (approving one's own revision…)."""

    status = 409


class TooSlow(UnderstandError):
    """A measurement went over its time limit and was stopped."""

    status = 504


class StoreUnavailable(UnderstandError):
    status = 503
