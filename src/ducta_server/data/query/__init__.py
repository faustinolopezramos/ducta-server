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

Reading datasets that are already written: which files make one up
(:func:`dataset_files`; :func:`ducta_server.data.locate.locate_dataset` finds them in a
project) and read-only, limited queries over them (:class:`QueryReader`, needs
``duckdb``). The SQL a query may be is :mod:`ducta_server.data.sql_select`.
"""

from ducta_server.data.datafiles import READABLE, DatasetFiles, dataset_files
from ducta_server.data.query.errors import (
    DatasetNotFound,
    DatasetNotReadable,
    QueryError,
    QueryTooSlow,
)

__all__ = [
    "READABLE",
    "DatasetFiles",
    "DatasetNotFound",
    "DatasetNotReadable",
    "QueryError",
    "QueryReader",
    "QueryTooSlow",
    "dataset_files",
]


def __getattr__(name: str):  # the reader imports DuckDB lazily, so does this name
    if name == "QueryReader":
        from ducta_server.data.query.reader import QueryReader

        return QueryReader
    raise AttributeError(name)
