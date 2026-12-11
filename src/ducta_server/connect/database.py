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

What a person does with a source database: test it, browse it, describe and preview a
table, and read one in batches to land it. It adds these to Ducta's read-only connector
(:class:`ducta.gate.gateway.database.Connector`), which holds the connection rules.
"""

from __future__ import annotations

from typing import Any, Dict, Iterator, List, Optional

from ducta.gate.gateway.database import Connector, DatabaseSpec, check_spec
from ducta.gate.gateway.source_errors import LandError

from ducta_server.connect.land.values import describe, rows_of

#: Schemas of the database itself, never offered.
SYSTEM_SCHEMAS = {
    "postgresql": {"pg_catalog", "information_schema", "pg_toast"},
    "mysql": {"mysql", "information_schema", "performance_schema", "sys"},
    "sqlserver": {"sys", "INFORMATION_SCHEMA", "guest", "db_owner", "db_accessadmin",
                  "db_securityadmin", "db_ddladmin", "db_backupoperator", "db_datareader",
                  "db_datawriter", "db_denydatareader", "db_denydatawriter"},
    "sqlite": set(),
    "databricks": {"information_schema"},
}  # fmt: skip

PREVIEW_MAX_ROWS = 500


class BrowsingConnector(Connector):
    """Ducta's connector plus what a person sees."""

    # ── what a person sees ──────────────────────────────────────────────────

    def test(self) -> Dict[str, Any]:
        from sqlalchemy import text

        try:
            with self.engine().connect() as conn:
                conn.execute(text("SELECT 1")).fetchall()
                version = conn.dialect.server_version_info
        except Exception as e:  # noqa: BLE001 — every driver raises its own errors
            raise self._failed(e) from e
        shown = ".".join(str(v) for v in version) if version else None
        return {"ok": True, "server_version": shown}

    def _inspector(self) -> Any:
        from sqlalchemy import inspect

        return inspect(self.engine())

    def list_schemas(self) -> List[str]:
        try:
            names = self._inspector().get_schema_names()
        except Exception as e:  # noqa: BLE001
            raise self._failed(e) from e
        hidden = SYSTEM_SCHEMAS[self.spec.kind]
        return [n for n in names if n not in hidden and not n.startswith("pg_temp")]

    def list_tables(self, schema: Optional[str] = None) -> List[Dict[str, str]]:
        schema = self._known_schema(schema)
        try:
            inspector = self._inspector()
            tables = inspector.get_table_names(schema=schema)
            views = inspector.get_view_names(schema=schema)
        except Exception as e:  # noqa: BLE001
            raise self._failed(e) from e
        return [{"name": t, "kind": "table"} for t in sorted(tables)] + [
            {"name": v, "kind": "view"} for v in sorted(views)
        ]

    def _known_schema(self, schema: Optional[str]) -> Optional[str]:
        if schema in (None, ""):
            return None
        if schema not in self.list_schemas():
            raise LandError(f"There is no schema '{schema}' in this database.")
        return schema

    def _table(self, schema: Optional[str], table: str) -> Any:
        """The table as the database describes it; refused unless the database lists it."""
        from sqlalchemy import MetaData, Table

        if table not in {t["name"] for t in self.list_tables(schema)}:
            raise LandError(f"There is no table '{table}' here.")
        try:
            return Table(table, MetaData(), schema=schema or None, autoload_with=self.engine())
        except Exception as e:  # noqa: BLE001
            raise self._failed(e) from e

    def describe(self, schema: Optional[str], table: str) -> Dict[str, Any]:
        """Columns and types, and what the database itself declares: primary key, foreign
        keys and the table's comment. A database that cannot say (no constraints, no
        comments) gives empty values, never an error."""
        reflected = self._table(schema, table)
        inspector = self._inspector()
        out: Dict[str, Any] = {
            "schema": schema,
            "table": table,
            "columns": describe((c.name, c.type) for c in reflected.columns),
            **declared_keys(inspector, schema, table),
            "comment": None,
        }
        try:
            out["comment"] = (inspector.get_table_comment(table, schema=schema or None) or {}).get(
                "text"
            )
        except Exception:  # noqa: BLE001 — SQLite and others have no table comments
            pass
        return out

    def preview(self, schema: Optional[str], table: str, limit: int = 50) -> Dict[str, Any]:
        from sqlalchemy import func, select

        reflected = self._table(schema, table)
        limit = max(1, min(int(limit), PREVIEW_MAX_ROWS))
        names = [c.name for c in reflected.columns]
        try:
            with self.engine().connect() as conn:
                rows = conn.execute(select(reflected).limit(limit)).fetchall()
                total = conn.execute(select(func.count()).select_from(reflected)).scalar()
        except Exception as e:  # noqa: BLE001
            raise self._failed(e) from e
        return {
            "schema": schema,
            "table": table,
            "columns": describe((c.name, c.type) for c in reflected.columns),
            "rows": rows_of(rows, names),
            "total_rows": int(total or 0),
        }

    def read_batches(
        self,
        schema: Optional[str],
        table: str,
        batch_size: int = 50_000,
        limit: Optional[int] = None,
    ) -> Iterator[Any]:
        """The table (its first *limit* rows, when given) as pandas DataFrames of at most
        *batch_size* rows."""
        import pandas as pd
        from sqlalchemy import select

        reflected = self._table(schema, table)
        statement = select(reflected)
        if limit is not None:
            statement = statement.limit(max(1, int(limit)))
        try:
            with self.engine().connect().execution_options(stream_results=True) as conn:
                yield from pd.read_sql(statement, conn, chunksize=batch_size)
        except LandError:
            raise
        except Exception as e:  # noqa: BLE001
            raise self._failed(e) from e


def declared_keys(inspector: Any, schema: Optional[str], table: str) -> Dict[str, Any]:
    """``{"primary_key": [...], "foreign_keys": [{"columns", "references": {"schema",
    "table", "columns"}}]}`` as the database declares them (empty when it declares none)."""
    primary: List[str] = []
    foreign: List[Dict[str, Any]] = []
    try:
        pk = inspector.get_pk_constraint(table, schema=schema or None) or {}
        primary = [str(c) for c in pk.get("constrained_columns") or []]
    except Exception:  # noqa: BLE001 — a database that cannot say: no declared key
        primary = []
    try:
        for fk in inspector.get_foreign_keys(table, schema=schema or None) or []:
            columns = [str(c) for c in fk.get("constrained_columns") or []]
            referred = [str(c) for c in fk.get("referred_columns") or []]
            if not columns or len(columns) != len(referred) or not fk.get("referred_table"):
                continue
            foreign.append(
                {
                    "columns": columns,
                    "references": {
                        # No schema named: the referenced table is in the same schema.
                        "schema": fk.get("referred_schema") or schema,
                        "table": str(fk["referred_table"]),
                        "columns": referred,
                    },
                }
            )
    except Exception:  # noqa: BLE001
        foreign = []
    return {"primary_key": primary, "foreign_keys": foreign}


DatabaseConnector = BrowsingConnector
check_database = check_spec

__all__ = [
    "BrowsingConnector",
    "DatabaseConnector",
    "DatabaseSpec",
    "check_database",
    "declared_keys",
]
