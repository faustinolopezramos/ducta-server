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

Where a catalog dataset is on this machine, as the project's configuration resolves it,
with the files that make it up (:mod:`ducta_server.data.datafiles`). It reads the project's
configuration, so it lives with the runs, not in :mod:`ducta.gate`.
"""

from __future__ import annotations

from pathlib import Path

from ducta_server.data.datafiles import READABLE, DatasetFiles, dataset_files, normal_format
from ducta_server.data.dataset_preview import dataset_location
from ducta_server.data.query.errors import DatasetNotFound, DatasetNotReadable


def locate_dataset(project_root: Path, env: str, dataset: str) -> DatasetFiles:
    """Where *dataset* is in *env*, as Ducta resolves it, with its data files.

    Raises :class:`DatasetNotFound` for a name the catalog does not declare, and
    :class:`DatasetNotReadable` for one that cannot be read here (remote, Delta, an
    unknown format, not written yet).
    """
    try:
        location, raw_format = dataset_location(Path(project_root), env, dataset)
    except KeyError as e:
        raise DatasetNotFound(f"No dataset '{dataset}' in this project.") from e
    fmt = normal_format(raw_format)
    if not location:
        raise DatasetNotReadable(f"The catalog gives '{dataset}' no path to read.")
    if "://" in location:
        raise DatasetNotReadable(
            f"'{dataset}' is in remote storage ({location}); only local data is read here."
        )
    if fmt == "delta":
        raise DatasetNotReadable(
            f"'{dataset}' is a Delta table: reading it needs Spark. Export it as Parquet, "
            "or profile it with `ducta profile` where Spark runs."
        )
    if fmt not in READABLE:
        raise DatasetNotReadable(
            f"Format '{fmt or 'unknown'}' is not read here ({', '.join(READABLE)} are)."
        )
    path = Path(location)
    if not path.exists():
        raise DatasetNotReadable(f"'{dataset}' has not been written in '{env}' yet.")
    files = dataset_files(path, fmt)
    if not files:
        raise DatasetNotReadable(f"No {fmt} files under {path}.")
    return DatasetFiles(name=dataset, format=fmt, path=path, files=files)
