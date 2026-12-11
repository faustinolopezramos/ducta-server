"""Which engine a project can run on: pandas when its data fits, Spark otherwise."""

from __future__ import annotations

from pathlib import Path

import ducta
import pandas as pd
import pytest
import yaml

from ducta_server.projects.store import engine


def _project(root: Path, catalog: str, rows: int = 50) -> Path:
    (root / "pipelines").mkdir(parents=True)
    (root / "ducta.yaml").write_text(
        "version: 2\nproject: proj  # keep this comment\npaths: {input: data, output: output}\n",
        encoding="utf-8",
    )
    (root / "catalog.yaml").write_text(catalog, encoding="utf-8")
    target = root / "data" / "sources" / "ventas"
    target.mkdir(parents=True)
    pd.DataFrame({"a": range(rows)}).to_parquet(target / "part-0.parquet", index=False)
    return root


LOCAL = "sources.ventas: {format: parquet, path: data/sources/ventas}\n"


def test_small_local_files_call_for_pandas(tmp_path):
    advice = engine.advise_engine(_project(tmp_path / "proj", LOCAL))
    assert advice["recommended"] == "pandas" and advice["current"] == "spark"
    assert not advice["chosen_explicitly"] and not advice["has_pipelines"]
    assert advice["data_bytes"] > 0


def test_the_formats_are_the_pandas_engines_own():
    from ducta.gate.pandas_io import READERS

    assert engine.pandas_formats() == sorted(READERS)


def test_a_project_with_pipelines_says_so(tmp_path):
    root = _project(tmp_path / "proj", LOCAL + "out.x: {format: parquet, path: output/x}\n")
    (root / "pipelines" / "etl.yaml").write_text(
        "nodes:\n  t:\n    run: src.t:run\n    inputs: {x: sources.ventas}\n    outputs: [out.x]\n",
        encoding="utf-8",
    )
    assert engine.advise_engine(root)["has_pipelines"]


def test_data_over_the_limit_calls_for_spark(tmp_path, monkeypatch):
    root = _project(tmp_path / "proj", LOCAL, rows=200_000)
    monkeypatch.setenv(engine.THRESHOLD_ENV, "1")
    advice = engine.advise_engine(root)
    assert advice["recommended"] == "spark"
    assert any("over the pandas limit" in r for r in advice["reasons"])


@pytest.mark.parametrize(
    "entry, reason",
    [
        ("{format: delta, path: data/d}", "only Spark reads"),
        ("{format: parquet, path: 's3://bucket/x'}", "remote storage (s3)"),
        ("{format: parquet, table: main.sales.orders}", "only Spark reads"),
        ("{format: avro, path: data/a}", "avro, which only Spark reads"),
    ],
)
def test_datasets_only_spark_reads_call_for_spark(tmp_path, entry, reason):
    advice = engine.advise_engine(_project(tmp_path / "proj", LOCAL + f"other.x: {entry}\n"))
    assert advice["recommended"] == "spark"
    assert any(reason in r for r in advice["reasons"]), advice["reasons"]


def test_set_engine_writes_a_valid_project_and_keeps_comments(tmp_path):
    root = _project(tmp_path / "proj", LOCAL)
    assert engine.set_engine(root, "pandas")["current"] == "pandas"
    text = (root / "ducta.yaml").read_text(encoding="utf-8")
    assert yaml.safe_load(text)["settings"]["engine"] == "pandas"
    assert "# keep this comment" in text
    assert engine.advise_engine(root)["chosen_explicitly"]
    with pytest.raises(ValueError, match="Unknown engine"):
        engine.set_engine(root, "duckdb")


def test_set_setting_refuses_a_dotted_key(tmp_path):
    from ducta_server.projects.store.store import V2ProjectStore

    store = V2ProjectStore.detect(_project(tmp_path / "proj", LOCAL))
    with pytest.raises(ValueError, match="one plain name"):
        store.set_setting("a.b", 1)
