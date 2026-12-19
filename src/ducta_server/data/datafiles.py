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

Which files make up a dataset: a file, or a folder of part files. Spark's bookkeeping
(``_delta_log``, ``_spark_metadata``, ``_temporary``, ``_SUCCESS``) and hidden files
(``.crc``) are not data, so nothing under a ``_`` or ``.`` name is listed.

The one place ducta-server answers it (:mod:`ducta_server.data.dataset_preview` and
:mod:`ducta_server.data.query` use it). Every package may import this module, so it imports nothing from ``ducta``.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path
from typing import Dict, List, Tuple

#: format -> the suffixes of its data files.
SUFFIXES: Dict[str, Tuple[str, ...]] = {
    "parquet": (".parquet",),
    "delta": (".parquet",),
    "csv": (".csv", ".tsv", ".txt"),
    "json": (".json", ".jsonl", ".ndjson"),
    "excel": (".xlsx", ".xlsm", ".xls"),
}
#: Formats the query service reads (Delta needs Spark: its log decides which files count).
READABLE = ("parquet", "csv", "json", "excel")
MAX_FILES = 20_000


def normal_format(value: object) -> str:
    """A catalog format as this module names it (``xlsx`` → ``excel``)."""
    fmt = str(getattr(value, "value", value) or "").lower()
    return "excel" if fmt in ("xlsx", "xls", "xlsm") else fmt


def dataset_files(path: Path, fmt: str, limit: int = MAX_FILES) -> List[Path]:
    """The data files of *path* (a file, or a folder of part files), sorted by name."""
    fmt = normal_format(fmt)
    suffixes = SUFFIXES.get(fmt, ())
    path = Path(path)
    if path.is_file():
        return [path.resolve()]
    found = []
    for f in islice(path.rglob("*"), limit):
        parts = f.relative_to(path).parts
        if any(p.startswith(("_", ".")) for p in parts) or not f.is_file():
            continue
        if f.name.lower().endswith(suffixes):
            found.append(f.resolve())
    return sorted(found)


@dataclass
class DatasetFiles:
    """A catalog dataset as files on this machine."""

    name: str
    format: str
    path: Path
    files: List[Path] = field(default_factory=list)

    def fingerprint(self) -> str:
        """Changes whenever a file is added, removed, resized or rewritten."""
        digest = hashlib.sha256()
        for f in self.files:
            stat = f.stat()
            digest.update(f"{f}:{stat.st_size}:{stat.st_mtime_ns}\n".encode())
        return digest.hexdigest()[:32]
