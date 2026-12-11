"""Files in storage as a source: folders, patterns, S3/GCS/ADLS through pyarrow.fs."""

from __future__ import annotations

import pandas as pd
import pyarrow.parquet as pq
import pytest
from ducta.gate.gateway.source_errors import LandError

from ducta_server.connect.land.storage import StorageConnector, StorageSpec, check_storage
from ducta_server.connect.land.tables import table_to_parquet

pytest.importorskip("duckdb")


@pytest.fixture
def folder(tmp_path):
    data = tmp_path / "exports" / "ventas"
    data.mkdir(parents=True)
    for month in ("01", "02", "03"):
        (data / f"ventas_2026_{month}.csv").write_text(f"store,amount\nA,{int(month) * 10}\nB,5\n")
    (data / "notes.txt").write_text("store,amount\nX,1\n")
    pd.DataFrame({"id": [1, 2]}).to_parquet(data / "ids.parquet", index=False)
    (data / "_SUCCESS").write_text("")
    return tmp_path


def _connector(folder):
    return StorageConnector(check_storage(StorageSpec(kind="folder", location="exports"), folder))


def test_folders_files_and_patterns_are_listed(folder):
    c = _connector(folder)
    assert c.list_schemas() == ["", "ventas"]
    tables = c.list_tables("ventas")
    assert {"name": "ventas_*.csv", "kind": "pattern"} in tables
    assert {"name": "ids.parquet", "kind": "file"} in tables
    assert not any(t["name"] == "_SUCCESS" for t in tables)
    assert c.test()["ok"]


def test_a_monthly_folder_of_csvs_becomes_one_dataset(folder, tmp_path):
    c = _connector(folder)
    preview = c.preview("ventas", "ventas_*.csv", limit=5)
    assert preview["files"] == ["ventas_2026_01.csv", "ventas_2026_02.csv", "ventas_2026_03.csv"]
    target = tmp_path / "ventas.parquet"
    assert table_to_parquet(c, "ventas", "ventas_*.csv", target)["rows"] == 6
    assert sorted(pq.read_table(target).to_pandas()["amount"]) == [5, 5, 5, 10, 20, 30]
    assert (
        table_to_parquet(c, "ventas", "ventas_*.csv", tmp_path / "s.parquet", max_rows=4)["rows"]
        == 4
    )
    assert c.describe("ventas", "ids.parquet")["columns"][0]["name"] == "id"


def test_files_of_a_pattern_must_share_their_columns(folder):
    (folder / "exports" / "ventas" / "ventas_2026_04.csv").write_text("shop,total\nA,1\n")
    with pytest.raises(LandError, match="other columns"):
        list(_connector(folder).read_batches("ventas", "ventas_*.csv"))


def test_a_folder_outside_the_workspace_or_a_metadata_endpoint_is_refused(folder, monkeypatch):
    with pytest.raises(LandError, match="inside the workspace"):
        check_storage(StorageSpec(kind="folder", location="../.."), folder)
    with pytest.raises(LandError, match="metadata"):
        check_storage(
            StorageSpec(kind="s3", location="b", endpoint="http://169.254.169.254"), folder
        )
    with pytest.raises(LandError, match="account name"):
        check_storage(StorageSpec(kind="adls", location="c"), folder)


@pytest.mark.parametrize("kind, extra", [("s3", {"region": "eu-west-1", "anonymous": True}),
                                         ("gcs", {"anonymous": True}),
                                         ("adls", {"account_name": "acct", "account_key": "a2V5"})])  # fmt: skip
def test_cloud_storage_builds_pyarrows_filesystem_under_its_bucket_and_prefix(kind, extra):
    import pyarrow.fs as pafs

    fs = StorageConnector(
        StorageSpec(kind=kind, location="bucket", prefix="raw/2026", **extra)
    ).fs()
    assert isinstance(fs, pafs.SubTreeFileSystem) and fs.base_path.rstrip("/") == "bucket/raw/2026"


def test_a_storage_error_never_shows_the_secret(folder):
    c = StorageConnector(StorageSpec(kind="s3", location="b", secret_key="TOPSECRET"))
    error = c._failed(RuntimeError("denied for key TOPSECRET"))
    assert "TOPSECRET" not in error.message
