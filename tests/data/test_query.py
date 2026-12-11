"""The query service: which files make a dataset, and read-only limited queries."""

from __future__ import annotations

from pathlib import Path

import ducta
import pandas as pd
import pytest

from ducta_server.data.datafiles import dataset_files
from ducta_server.data.locate import locate_dataset
from ducta_server.data.query.errors import (
    DatasetNotFound,
    DatasetNotReadable,
    QueryError,
    QueryTooSlow,
)
from ducta_server.data.query.reader import QueryReader
from ducta_server.data.sql_select import validate_select

pytest.importorskip("duckdb")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "pipelines").mkdir(parents=True)
    (root / "ducta.yaml").write_text(
        "version: 2\nproject: proj\npaths: {input: data, output: output}\n", encoding="utf-8"
    )
    (root / "catalog.yaml").write_text(
        "sources.ventas: {format: parquet, path: data/sources/ventas}\n"
        "sources.clientes: {format: parquet, path: data/sources/clientes}\n"
        "remote.x: {format: parquet, path: 's3://bucket/x'}\n"
        "lake.d: {format: delta, path: data/d}\n",
        encoding="utf-8",
    )
    ventas = root / "data" / "sources" / "ventas"
    ventas.mkdir(parents=True)
    pd.DataFrame({"id": range(400), "cliente": [i % 10 for i in range(400)]}).to_parquet(
        ventas / "part-0.parquet", index=False
    )
    (ventas / "_SUCCESS").write_text("")
    (ventas / ".part-0.parquet.crc").write_text("")
    clientes = root / "data" / "sources" / "clientes"
    clientes.mkdir(parents=True)
    pd.DataFrame({"id": range(10)}).to_parquet(clientes / "part-0.parquet", index=False)
    return root


def test_bookkeeping_files_are_not_data(project):
    files = dataset_files(project / "data" / "sources" / "ventas", "parquet")
    assert [f.name for f in files] == ["part-0.parquet"]


def test_locate_refuses_what_it_cannot_read(project):
    assert locate_dataset(project, "dev", "sources.ventas").format == "parquet"
    with pytest.raises(DatasetNotFound):
        locate_dataset(project, "dev", "nope")
    with pytest.raises(DatasetNotReadable, match="remote storage"):
        locate_dataset(project, "dev", "remote.x")
    with pytest.raises(DatasetNotReadable, match="Delta"):
        locate_dataset(project, "dev", "lake.d")
    assert isinstance(DatasetNotFound("x"), QueryError)


def test_the_reader_is_locked_and_measures(project):
    files = [locate_dataset(project, "dev", d) for d in ("sources.ventas", "sources.clientes")]
    with QueryReader(files) as rd:
        assert rd.count(0) == 400
        assert rd.distinct_count(0, ["cliente"]) == 10
        assert rd.inclusion(0, "cliente", 1, "id") == {"found": 10, "distinct": 10}
        assert len(rd.sample(50, 0)) == 50
        with pytest.raises(DatasetNotFound):
            rd.distinct_count(0, ["nope"])
        for sql in (
            "SELECT * FROM read_csv('/etc/passwd')",
            "SET enable_external_access = true",
            "SET memory_limit = '64GB'",
        ):
            with pytest.raises(Exception):  # noqa: B017 — DuckDB's own error types
                rd.select(sql, 10)
        columns, rows, more = rd.select(
            validate_select("SELECT id FROM t0", {"t0": {"id"}}, max_rows=3).sql, 3
        )
        assert columns == ["id"] and len(rows) == 3 and more is False


def test_a_slow_query_is_stopped(project):
    files = [locate_dataset(project, "dev", "sources.ventas")]
    with QueryReader(files, timeout=1) as rd:
        with pytest.raises(QueryTooSlow):
            rd.select("SELECT count(*) FROM range(10000000000) a, range(1000) b", 1)
