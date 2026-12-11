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

Bringing data into a dataset without Spark (``pip install ducta-server``):

* :mod:`ducta_server.connect.land.files` — CSV and Excel previewed and landed as Parquet
  (:func:`~ducta_server.connect.land.files.land_file`);
* :mod:`ducta_server.connect.database` — read-only database access over SQLAlchemy
  (:class:`~ducta_server.connect.database.BrowsingConnector`);
* :mod:`ducta_server.connect.land.tables` — a table landed as Parquet
  (:func:`~ducta_server.connect.land.tables.table_to_parquet`);
* :mod:`ducta_server.connect.land.values` — column kinds and JSON-ready cells.

The same connector reads ``kind: ingest`` nodes on the pandas engine.
"""

from ducta.gate.gateway.source_errors import FileNotReadable, LandError, SourceUnreachable

__all__ = ["FileNotReadable", "LandError", "SourceUnreachable"]
