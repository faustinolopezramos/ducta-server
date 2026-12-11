"""Dataset previews read through the query service, typed as the engine reads the data."""

from __future__ import annotations

import pytest

from ducta_server.data.dataset_preview import PreviewUnavailable, read_frame

pytest.importorskip("duckdb")


def test_a_csv_previews_with_its_dates_left_as_text(tmp_path):
    folder = tmp_path / "sales"
    folder.mkdir()
    (folder / "part-0.csv").write_text(
        "id,ts,amount,paid\no1,2024-01-02 10:00:00,1.5,true\no2,2024-01-03 11:00:00,2,false\n"
    )
    df, columns, total = read_frame(str(folder), "csv", limit=1)
    assert len(df) == 1 and total is None
    types = {c["name"]: c["type"] for c in columns}
    assert types == {"id": "string", "ts": "string", "amount": "double", "paid": "bool"}


def test_a_parquet_previews_with_its_arrow_types_and_count(tmp_path):
    pd = pytest.importorskip("pandas")
    folder = tmp_path / "orders"
    folder.mkdir()
    pd.DataFrame({"n": [1, 2, 3], "s": ["a", "b", "c"]}).to_parquet(folder / "part-0.parquet")
    df, columns, total = read_frame(str(folder), "parquet", limit=2)
    assert len(df) == 2 and total == 3
    assert {c["name"]: c["type"] for c in columns} == {"n": "int64", "s": "string"}


def test_what_cannot_be_previewed_says_why(tmp_path):
    with pytest.raises(PreviewUnavailable, match="Not materialized"):
        read_frame(str(tmp_path / "missing"), "csv")
    (tmp_path / "empty").mkdir()
    with pytest.raises(PreviewUnavailable, match="No data files"):
        read_frame(str(tmp_path / "empty"), "csv")
