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

The query service: read-only, resource-limited queries over local datasets, on an
embedded DuckDB (``pip install ducta-server``). It is not a pipeline engine: pipelines
run on pandas or Spark. It answers questions about data that is already written.

Each dataset is a view ``t0``, ``t1``… in the order given. Before any query runs:

* only those datasets' files can be read (``allowed_paths``,
  ``enable_external_access = false``);
* memory and threads are capped, then the configuration is locked;
* every statement has a wall-clock timeout (``interrupt()``).

Limits: ``DUCTA_QUERY_MEMORY_MB`` (1024) and ``DUCTA_QUERY_TIMEOUT_SECONDS`` (120), or
the ``memory_mb`` / ``timeout`` a caller passes.
"""

from __future__ import annotations

import os
import threading
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, TypeVar

from ducta_server.data.datafiles import DatasetFiles
from ducta_server.data.query.errors import DatasetNotFound, DatasetNotReadable, QueryTooSlow

#: Rows per-column statistics are measured on (the row count is always exact).
DEFAULT_SAMPLE_ROWS = 100_000
#: Distinct values read per column when matching keys across tables.
DISTINCT_CAP = 50_000

T = TypeVar("T")


def int_env(name: str, default: int) -> int:
    """A positive whole number from the environment variable *name*, else *default*."""
    try:
        value = int(os.environ.get(name, default))
    except ValueError:
        return default
    return value if value > 0 else default


def memory_limit_mb() -> int:
    return int_env("DUCTA_QUERY_MEMORY_MB", 1024)


def timeout_seconds() -> int:
    return int_env("DUCTA_QUERY_TIMEOUT_SECONDS", 120)


def quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _first_line(error: Exception) -> str:
    text = str(error).strip().splitlines()
    return text[0][:300] if text else type(error).__name__


class QueryReader:
    """Read-only access to some datasets, each a view named ``t0``, ``t1``… in order."""

    def __init__(
        self,
        datasets: Sequence[DatasetFiles],
        *,
        timeout: Optional[int] = None,
        memory_mb: Optional[int] = None,
        infer_dates: bool = True,
    ) -> None:
        #: Whether a CSV column of dates reads as dates. Off, a CSV reads as the engine
        #: reads it (numbers and booleans typed, dates left as text).
        self.infer_dates = infer_dates
        try:
            import duckdb
        except ImportError as e:  # pragma: no cover - depends on the install
            raise DatasetNotReadable(
                "The query service needs DuckDB: pip install ducta-server"
            ) from e

        self.datasets = list(datasets)
        self.timeout = timeout or timeout_seconds()
        self.memory_mb = memory_mb or memory_limit_mb()
        self.con = duckdb.connect()
        self.con.execute("SET threads TO 2")
        self.con.execute(f"SET memory_limit = '{int(self.memory_mb)}MB'")
        allowed = [str(f) for d in self.datasets if d.format != "excel" for f in d.files]
        self.con.execute("SET allowed_paths = ?", [allowed])
        self.con.execute("SET enable_external_access = false")
        self.columns: List[List[str]] = []
        current = "the data"
        try:
            for i, d in enumerate(self.datasets):
                current = d.name
                self._open(i, d)
                self.columns.append(
                    [str(c) for c in self.con.execute(f"SELECT * FROM t{i} LIMIT 0").df().columns]
                )
        except Exception as e:  # noqa: BLE001 — an unreadable file is the data's problem
            self.close()
            raise DatasetNotReadable(f"Could not read '{current}': {_first_line(e)}") from e
        self.con.execute("SET lock_configuration = true")

    def _open(self, i: int, d: DatasetFiles) -> None:
        files = [str(f) for f in d.files]
        if d.format == "parquet":
            self.con.read_parquet(files).create_view(f"t{i}")
        elif d.format == "csv":
            if self.infer_dates:
                self.con.read_csv(files).create_view(f"t{i}")
            else:
                plain = ["BOOLEAN", "BIGINT", "DOUBLE", "VARCHAR"]
                self.con.read_csv(files, auto_type_candidates=plain).create_view(f"t{i}")
        elif d.format == "json":
            self.con.read_json(files).create_view(f"t{i}")
        else:  # excel: Ducta's pandas reader (calamine), registered as a view
            from ducta import PandasExcelReader

            frame = PandasExcelReader({}).read(str(d.path), {})
            self.con.register(f"t{i}", frame)

    def __enter__(self) -> "QueryReader":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def close(self) -> None:
        try:
            self.con.close()
        except Exception:  # noqa: BLE001 — closing: a connection that is already gone is closed
            pass

    def _run(self, fn: Callable[[], T]) -> T:
        import duckdb

        timer = threading.Timer(self.timeout, self.con.interrupt)
        timer.start()
        try:
            return fn()
        except duckdb.InterruptException as e:
            raise QueryTooSlow(
                f"Reading the data took longer than {self.timeout} s and was stopped."
            ) from e
        except duckdb.OutOfMemoryException as e:
            raise QueryTooSlow(
                f"Reading the data needed more than {self.memory_mb} MB and was stopped."
            ) from e
        finally:
            timer.cancel()

    def column(self, i: int, column: str) -> str:
        """*column* of dataset *i*, quoted; refused when the dataset has no such column."""
        if column not in self.columns[i]:
            raise DatasetNotFound(f"'{self.datasets[i].name}' has no column '{column}'.")
        return quote(column)

    def select(self, sql: str, max_rows: int) -> Tuple[List[str], List[tuple], bool]:
        """``(columns, rows, more)`` of a ``SELECT`` the caller validated
        (``ducta_server.data.sql_select.validate_select``). At most *max_rows* rows are fetched; ``more``
        says whether there were others. The configuration is locked, so the statement
        cannot reach other files or change limits."""

        def fetch() -> Tuple[List[str], List[tuple], bool]:
            cursor = self.con.execute(sql)
            columns = [str(d[0]) for d in cursor.description or []]
            rows = cursor.fetchmany(max_rows + 1)
            return columns, [tuple(r) for r in rows[:max_rows]], len(rows) > max_rows

        return self._run(fetch)

    def count(self, i: int = 0) -> int:
        return int(
            self._run(lambda: self.con.execute(f"SELECT count(*) FROM t{i}").fetchall())[0][0]
        )

    def head(self, rows: int, i: int = 0) -> Any:
        """The first *rows* rows of dataset *i*, as a pandas frame."""
        return self._run(lambda: self.con.execute(f"SELECT * FROM t{i} LIMIT {int(rows)}").df())

    def column_types(self, i: int = 0) -> List[Dict[str, str]]:
        """``[{"name", "type"}]`` of dataset *i*, named as Arrow names types (``string``,
        ``int64``, ``double``, ``timestamp[us]``…), as Parquet files and previews do."""
        schema = self._run(lambda: self.con.sql(f"SELECT * FROM t{i} LIMIT 0").arrow().schema)
        return [{"name": f.name, "type": str(f.type)} for f in schema]

    def sample(self, rows: int, i: int = 0, total: Optional[int] = None) -> Any:
        """Every row when there are at most *rows*, else a reservoir sample (repeatable)."""
        total = self.count(i) if total is None else total
        sql = f"SELECT * FROM t{i}"
        if total > rows:
            sql += f" USING SAMPLE reservoir({int(rows)} ROWS) REPEATABLE (42)"
        return self._run(lambda: self.con.execute(sql).df())

    def distinct_count(self, i: int, columns: Sequence[str]) -> int:
        """Distinct combinations of *columns* over rows where none is null."""
        cols = ", ".join(self.column(i, c) for c in columns)
        nonnull = " AND ".join(f"{self.column(i, c)} IS NOT NULL" for c in columns)
        sql = f"SELECT count(*) FROM (SELECT DISTINCT {cols} FROM t{i} WHERE {nonnull})"
        return int(self._run(lambda: self.con.execute(sql).fetchall())[0][0])

    def nonnull_count(self, i: int, columns: Sequence[str]) -> int:
        nonnull = " AND ".join(f"{self.column(i, c)} IS NOT NULL" for c in columns)
        sql = f"SELECT count(*) FROM t{i} WHERE {nonnull}"
        return int(self._run(lambda: self.con.execute(sql).fetchall())[0][0])

    def inclusion_many(
        self, child: int, columns: Sequence[str], parent: int, keys: Sequence[str]
    ) -> Dict[str, int]:
        """:meth:`inclusion` for a composite key: the combinations of *columns* found in *keys*."""
        if len(columns) != len(keys) or not columns:
            raise ValueError("a composite key pairs as many columns on each side")

        def joined(i: int, cols: Sequence[str]) -> str:
            parts = ", ".join(f"trim(CAST({self.column(i, c)} AS VARCHAR))" for c in cols)
            return f"concat_ws(chr(31), {parts})"

        nonnull = " AND ".join(f"{self.column(child, c)} IS NOT NULL" for c in columns)
        sql = (
            f"SELECT count(*) FILTER (WHERE p.v IS NOT NULL), count(*) FROM "
            f"(SELECT DISTINCT {joined(child, columns)} AS v FROM t{child} WHERE {nonnull} "
            f"LIMIT {DISTINCT_CAP}) AS ch "
            f"LEFT JOIN (SELECT DISTINCT {joined(parent, keys)} AS v FROM t{parent}) AS p ON ch.v = p.v"
        )
        found, total = self._run(lambda: self.con.execute(sql).fetchall())[0]
        return {"found": int(found), "distinct": int(total)}

    def inclusion(self, child: int, column: str, parent: int, key: str) -> Dict[str, int]:
        """How many distinct values of *column* (up to :data:`DISTINCT_CAP`) exist in *key*,
        both compared as trimmed text (an integer key matches the same number in text)."""
        c, k = self.column(child, column), self.column(parent, key)
        sql = (
            f"SELECT count(*) FILTER (WHERE p.v IS NOT NULL), count(*) FROM "
            f"(SELECT DISTINCT trim(CAST({c} AS VARCHAR)) AS v FROM t{child} "
            f"WHERE {c} IS NOT NULL LIMIT {DISTINCT_CAP}) AS ch "
            f"LEFT JOIN (SELECT DISTINCT trim(CAST({k} AS VARCHAR)) AS v FROM t{parent}) AS p "
            "ON ch.v = p.v"
        )
        found, total = self._run(lambda: self.con.execute(sql).fetchall())[0]
        return {"found": int(found), "distinct": int(total)}
