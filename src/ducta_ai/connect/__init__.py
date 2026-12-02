"""
Copyright (C) 2024-2026 Faustino Lopez Ramos

This file is part of ducta_ai.

Licensed under the Apache License, Version 2.0 (the "License"); you may not
use this file except in compliance with the License. You may obtain a copy
of the License at

    https://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
License for the specific language governing permissions and limitations
under the License.SPDX-License-Identifier: Apache-2.0

DUCTA CONNECT: bring a user's data in — files (CSV, Excel) and databases (PostgreSQL,
SQLite; MySQL and SQL Server with their drivers) — previewed, then imported as Parquet
into a Ducta project and declared in its catalog (ADR 0003).

* :mod:`~ducta_ai.connect.files` — validate, inspect, preview and import an upload;
* database connectors are Ducta's (``ducta_ai.connect.database``, ``ducta_ai.connect.land``);
* :mod:`~ducta_ai.connect.secrets` — credentials, encrypted at rest or referenced in a secret manager;
* :mod:`~ducta_ai.connect.registry` — the sources a project has, in the server's database;
* :mod:`~ducta_ai.connect.importer` — write Parquet and declare it in the catalog;
* :mod:`~ducta_ai.connect.connectors` — the connector interface and its registry;
* :mod:`~ducta_ai.connect.explore` — a bounded sample profiled before importing;
* :mod:`~ducta_ai.connect.engine_choice` — pandas or Spark, by what the data needs.

Nothing here needs Spark.
"""
