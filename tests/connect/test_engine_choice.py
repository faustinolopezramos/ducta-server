"""When CONNECT acts on Ducta's engine advice (ADR 0003 §7).

What a project can run on is Ducta's (``ducta.advise_engine``, tested in Ducta's
``tests/project_store/test_engine.py``); here, only the platform's rule for applying it.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import yaml

from ducta_server.connect import engine_choice
from ducta_server.connect.errors import ConnectError


def _project(root: Path, rows: int = 50) -> Path:
    (root / "pipelines").mkdir(parents=True)
    (root / "ducta.yaml").write_text(
        "version: 2\nproject: proj\npaths: {input: data, output: output}\n", encoding="utf-8"
    )
    (root / "catalog.yaml").write_text(
        "sources.ventas: {format: parquet, path: data/sources/ventas}\n", encoding="utf-8"
    )
    target = root / "data" / "sources" / "ventas"
    target.mkdir(parents=True)
    pd.DataFrame({"a": range(rows)}).to_parquet(target / "part-0.parquet", index=False)
    return root


def _engine(root: Path):
    return (yaml.safe_load((root / "ducta.yaml").read_text()).get("settings") or {}).get("engine")


def test_a_new_project_whose_data_fits_gets_pandas_once(tmp_path):
    root = _project(tmp_path / "proj")
    assert engine_choice.apply_if_new(root) == "pandas"
    assert _engine(root) == "pandas"
    assert engine_choice.apply_if_new(root) is None  # chosen now: never changed again


def test_a_project_with_pipelines_is_never_switched(tmp_path):
    root = _project(tmp_path / "proj")
    (root / "catalog.yaml").write_text(
        (root / "catalog.yaml").read_text() + "out.x: {format: parquet, path: output/x}\n"
    )
    (root / "pipelines" / "etl.yaml").write_text(
        "nodes:\n  t:\n    run: src.t:run\n    inputs: {x: sources.ventas}\n    outputs: [out.x]\n"
    )
    assert engine_choice.apply_if_new(root) is None
    assert _engine(root) is None


def test_nothing_is_applied_when_ducta_advises_spark(tmp_path, monkeypatch):
    root = _project(tmp_path / "proj", rows=200_000)
    monkeypatch.setenv("DUCTA_PANDAS_MAX_MB", "1")
    assert engine_choice.apply_if_new(root) is None
    assert _engine(root) is None


def test_errors_from_ducta_are_connect_errors(tmp_path):
    root = _project(tmp_path / "proj")
    with pytest.raises(ConnectError, match="Unknown engine"):
        engine_choice.set_engine(root, "duckdb")
    with pytest.raises(ConnectError, match="not a Ducta project"):
        engine_choice.recommend(tmp_path / "nothing")
