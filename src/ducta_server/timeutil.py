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

The current UTC time, in the three shapes this server writes. Which shape a record
uses is part of what is already stored (files, the database, certificates), and some
of them are compared as text: each place keeps its own, through one function.
"""

from __future__ import annotations

from datetime import datetime, timezone

__all__ = ["utc_iso", "utc_iso_z", "utc_now"]


def utc_now() -> datetime:
    """The current time, aware, in UTC."""
    return datetime.now(timezone.utc)


def utc_iso(timespec: str = "auto") -> str:
    """``2026-10-15T14:30:00+00:00`` (``timespec="seconds"``), or with microseconds."""
    return utc_now().isoformat(timespec=timespec)


def utc_iso_z() -> str:
    """``2026-10-15T14:30:00.123456Z``: the shape of certificates, ledgers and imports."""
    return utc_iso().replace("+00:00", "Z")
