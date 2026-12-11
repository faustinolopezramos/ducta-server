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

UNDERSTAND's way to the data: Ducta's query service (:class:`ducta_server.data.query.reader.QueryReader`,
:func:`ducta_server.data.locate.locate_dataset`), with UNDERSTAND's limits and errors.

Reading datasets is the engine's (ADR 0001 §6). This module only passes UNDERSTAND's
limits (``DUCTA_UNDERSTAND_MEMORY_MB``, ``DUCTA_UNDERSTAND_TIMEOUT_SECONDS``) and turns
Ducta's query errors into :mod:`ducta_server.understand.errors`, which carry HTTP statuses.
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
from typing import Any, Callable, Iterator, Optional, Sequence, TypeVar

from ducta_server.data.datafiles import READABLE, DatasetFiles
from ducta_server.data.locate import locate_dataset
from ducta_server.data.query.errors import (
    DatasetNotFound,
    DatasetNotReadable,
    QueryError,
    QueryTooSlow,
)
from ducta_server.data.query.reader import DEFAULT_SAMPLE_ROWS, DISTINCT_CAP, QueryReader, quote
from ducta_server.understand.errors import NotFound, NotReadable, TooSlow, UnderstandError

__all__ = [
    "DEFAULT_SAMPLE_ROWS",
    "DISTINCT_CAP",
    "READABLE",
    "DatasetFiles",
    "Reader",
    "locate",
    "memory_limit_mb",
    "quote",
    "timeout_seconds",
]

T = TypeVar("T")


def _int_env(name: str, default: int) -> int:
    try:
        value = int(os.environ.get(name, default))
    except ValueError:
        return default
    return value if value > 0 else default


def memory_limit_mb() -> int:
    return _int_env("DUCTA_UNDERSTAND_MEMORY_MB", 1024)


def timeout_seconds() -> int:
    return _int_env("DUCTA_UNDERSTAND_TIMEOUT_SECONDS", 120)


def understand_error(error: QueryError) -> UnderstandError:
    """Ducta's query error as UNDERSTAND's (with its HTTP status and setting names)."""
    message = str(getattr(error, "message", None) or error)
    if isinstance(error, QueryTooSlow):
        setting = (
            "DUCTA_UNDERSTAND_TIMEOUT_SECONDS"
            if "longer than" in message
            else "DUCTA_UNDERSTAND_MEMORY_MB"
        )
        return TooSlow(f"{message[:-1]} ({setting}).")
    if isinstance(error, DatasetNotFound):
        return NotFound(message)
    if isinstance(error, DatasetNotReadable):
        return NotReadable(message)
    return UnderstandError(message)


@contextlib.contextmanager
def _translated() -> Iterator[None]:
    try:
        yield
    except QueryError as e:
        raise understand_error(e) from e


def locate(project_root: Path, env: str, dataset: str) -> DatasetFiles:
    """Where *dataset* is in *env*, with its data files (:func:`ducta_server.data.locate.locate_dataset`)."""
    with _translated():
        return locate_dataset(Path(project_root), env, dataset)


class Reader(QueryReader):
    """:class:`ducta_server.data.query.reader.QueryReader` with UNDERSTAND's limits and errors."""

    def __init__(self, datasets: Sequence[DatasetFiles], *, timeout: Optional[int] = None) -> None:
        with _translated():
            super().__init__(
                datasets, timeout=timeout or timeout_seconds(), memory_mb=memory_limit_mb()
            )

    def _run(self, fn: Callable[[], T]) -> T:
        with _translated():
            return super()._run(fn)

    def column(self, i: int, column: str) -> str:
        with _translated():
            return super().column(i, column)

    # The name UNDERSTAND and the analyst have always used.
    def _column(self, i: int, column: str) -> str:
        return self.column(i, column)

    def __enter__(self) -> "Reader":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
