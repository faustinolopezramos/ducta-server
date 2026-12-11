"""CONNECT files: what is accepted, what is detected, what a preview and an import show."""

from __future__ import annotations

import codecs
import zipfile
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import pytest

from ducta_server.connect import files
from ducta_server.connect.errors import ConnectError, FileRejected, FileTooLarge


def _write(tmp_path: Path, name: str, data: bytes) -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


SALES = "id;customer;amount;day\n1;Ana;10,5;2026-01-02\n2;Luis;7;2026-01-03\n"


# ── what is accepted ────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", ["a.csv", "a.TSV", "a.txt", "a.xlsx", "a.xls"])
def test_supported_extensions(name):
    assert files.kind_for(name) in ("csv", "xlsx", "xls")


@pytest.mark.parametrize("name", ["a.xlsm", "a.xlsb", "a.exe", "a.json", "noext"])
def test_other_extensions_and_macro_workbooks_are_refused(name):
    with pytest.raises(FileRejected):
        files.kind_for(name)


def test_a_client_folder_never_reaches_the_name():
    assert files.clean_filename("../../etc/passwd.csv") == "passwd.csv"
    assert files.clean_filename("C:\\Users\\x\\ventas.xlsx") == "ventas.xlsx"
    with pytest.raises(FileRejected):
        files.clean_filename("..")


def test_an_empty_file_is_refused(tmp_path):
    with pytest.raises(FileRejected, match="empty"):
        files.check_content(_write(tmp_path, "a.csv", b""), "csv")


@pytest.mark.parametrize(
    "head",
    [b"MZ\x90\x00", b"\x7fELF", b"%PDF-1.7", b"PK\x03\x04", bytes.fromhex("d0cf11e0a1b11ae1")],
)
def test_a_binary_file_named_csv_is_refused(tmp_path, head):
    with pytest.raises(FileRejected, match="binary"):
        files.check_content(_write(tmp_path, "a.csv", head + b"\x00" * 32), "csv")


def test_a_workbook_whose_content_is_not_one_is_refused(tmp_path):
    with pytest.raises(FileRejected, match="not an .xlsx"):
        files.check_content(_write(tmp_path, "a.xlsx", b"id,name\n1,a\n"), "xlsx")
    with pytest.raises(FileRejected, match="not an .xls"):
        files.check_content(_write(tmp_path, "a.xls", b"PK\x03\x04junk"), "xls")


def _xlsx(tmp_path: Path, name: str = "book.xlsx", **sheets: pd.DataFrame) -> Path:
    path = tmp_path / name
    with pd.ExcelWriter(path) as writer:
        for sheet, frame in (sheets or {"Sheet1": pd.DataFrame({"a": [1]})}).items():
            frame.to_excel(writer, sheet_name=sheet, index=False)
    return path


def test_a_workbook_with_macros_is_refused_whatever_its_name(tmp_path):
    path = _xlsx(tmp_path)
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr("xl/vbaProject.bin", b"\x00" * 10)
    with pytest.raises(FileRejected, match="macros"):
        files.check_content(path, "xlsx")


def test_a_zip_bomb_is_refused(tmp_path):
    path = tmp_path / "bomb.xlsx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("xl/worksheets/sheet1.xml", b"0" * (50 * 1024 * 1024))
    with pytest.raises(FileRejected, match="expands"):
        files.check_content(path, "xlsx")


def test_a_workbook_over_the_excel_limit_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("DUCTA_EXCEL_MAX_MB", "1")
    path = _write(tmp_path, "big.xls", bytes.fromhex("d0cf11e0a1b11ae1") + b"\x00" * (2 * files.MB))
    with pytest.raises(FileTooLarge):
        files.check_content(path, "xls")


def test_the_upload_limit_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("DUCTA_UPLOAD_MAX_MB", "3")
    assert files.max_upload_bytes() == 3 * files.MB


# ── reading is Ducta's (tests/gate/land/test_files.py there); here, the adapter ─────


def test_the_preview_labels_columns_and_refusals_are_connect_errors(tmp_path):
    from ducta_server.connect.errors import CONNECT_ERRORS

    preview = files.preview(_write(tmp_path, "a.csv", SALES.encode()), "csv", {})
    labels = {c["name"]: c["label"] for c in preview["columns"]}
    assert labels == {"id": "Whole number", "customer": "Text", "amount": "Decimal", "day": "Date"}
    with pytest.raises(CONNECT_ERRORS, match="encoding"):
        files.preview(_write(tmp_path, "b.csv", SALES.encode()), "csv", {"encoding": "klingon"})
