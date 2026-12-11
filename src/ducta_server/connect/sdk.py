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

The connector SDK's conformance check (ADR 0003 §8): what a connector of another package
must do before DUCTA lists it. Run it in that package's tests:

.. code-block:: python

    from ducta_server.connect.sdk import check_conformance

    def test_my_connector_conforms(tmp_path):
        assert check_conformance(MY_TYPE, {"host": "...", ...}, tmp_path) == []

It checks the type, then on a live system: it opens and tests; lists schemas and tables;
a preview honours its limit and describes its columns; a sample (``read_batches`` with a
``limit``) honours it; ``describe`` names the columns; ``close`` can be called twice. And
it refuses a cloud metadata address as host, when the connector takes one.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from ducta_server.connect.connectors import ConnectorType, check_type
from ducta_server.connect.errors import CONNECT_ERRORS


def check_conformance(
    connector_type: ConnectorType,
    config: Dict[str, Any],
    workspace: Path,
    *,
    schema: Optional[str] = None,
    table: Optional[str] = None,
) -> List[str]:
    """What *connector_type* does wrong against a live system reachable with *config*
    (empty: it conforms). *schema*/*table* pick the object to read (default: the first)."""
    problems: List[str] = []
    try:
        check_type(connector_type)
    except CONNECT_ERRORS as e:
        return [f"type: {getattr(e, 'message', e)}"]
    try:
        connector = connector_type.open(dict(config), Path(workspace))
    except Exception as e:  # noqa: BLE001
        return [f"open: {type(e).__name__}: {e}"]
    try:
        tested = connector.test()
        if not isinstance(tested, dict) or not tested.get("ok"):
            problems.append("test() must return {'ok': True, ...}")
        schemas = connector.list_schemas()
        if not isinstance(schemas, list):
            problems.append("list_schemas() must return a list")
        schema = schema if schema is not None else (schemas[0] if schemas else None)
        tables = connector.list_tables(schema)
        if not all(isinstance(t, dict) and "name" in t and "kind" in t for t in tables):
            problems.append("list_tables() must return [{'name', 'kind'}]")
        table = table or (tables[0]["name"] if tables else None)
        if table is None:
            problems.append("no table to read: give one")
        else:
            preview = connector.preview(schema, table, limit=2)
            if len(preview.get("rows") or []) > 2:
                problems.append("preview() returned more rows than its limit")
            if not all("name" in c and "kind" in c for c in preview.get("columns") or []):
                problems.append("preview() must describe columns with 'name' and 'kind'")
            read = sum(len(f) for f in connector.read_batches(schema, table, batch_size=1, limit=1))
            if read > 1:
                problems.append("read_batches(limit=1) read more than one row")
            if "describe" in connector_type.capabilities and not connector.describe(
                schema, table
            ).get("columns"):
                problems.append("describe() must name the columns")
    except Exception as e:  # noqa: BLE001
        problems.append(f"{type(e).__name__}: {e}")
    finally:
        connector.close()
        try:
            connector.close()
        except Exception as e:  # noqa: BLE001
            problems.append(f"close() twice failed: {e}")
    if "host" in config:
        try:
            unsafe = connector_type.open({**config, "host": "169.254.169.254"}, Path(workspace))
            unsafe.test()
            problems.append("a cloud metadata address as host was not refused")
        except CONNECT_ERRORS:
            pass
        except Exception as e:  # noqa: BLE001
            if "metadata" not in str(e):
                problems.append(f"a metadata host failed without saying why: {e}")
    return problems
