"""Landing CSV and Excel files: dialect, encoding, types, bad rows, sheets."""

from __future__ import annotations

import codecs
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import pytest
from ducta.gate.gateway.source_errors import LandError

from ducta_server.connect.land import files

pytest.importorskip("duckdb")
pytest.importorskip("python_calamine")


def _write(tmp_path: Path, name: str, data: bytes) -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


SALES = "id;customer;amount;day\n1;Ana;10,5;2026-01-02\n2;Luis;7;2026-01-03\n"


def _xlsx(tmp_path: Path, name: str = "book.xlsx", **sheets: pd.DataFrame) -> Path:
    path = tmp_path / name
    with pd.ExcelWriter(path) as writer:
        for sheet, frame in (sheets or {"Sheet1": pd.DataFrame({"a": [1]})}).items():
            frame.to_excel(writer, sheet_name=sheet, index=False)
    return path


# ── CSV ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "encoding, data",
    [
        ("utf-8", SALES.replace("Ana", "Añá").encode("utf-8")),
        ("utf-8-sig", codecs.BOM_UTF8 + SALES.replace("Ana", "Añá").encode("utf-8")),
        ("cp1252", SALES.replace("Ana", "Añá").encode("cp1252")),
        ("utf-16", SALES.replace("Ana", "Añá").encode("utf-16")),
    ],
)
def test_the_encoding_is_detected_and_text_reads_right(tmp_path, encoding, data):
    preview = files.preview(_write(tmp_path, "a.csv", data), "csv", {})
    assert preview["detected"]["encoding"] == encoding
    assert preview["rows"][0]["customer"] == "Añá"


@pytest.mark.parametrize("delimiter", [",", ";", "\t", "|"])
def test_the_separator_is_detected(tmp_path, delimiter):
    text = "id{d}name{d}city\n1{d}Ana{d}Lima\n2{d}Luis{d}Quito\n".format(d=delimiter)
    preview = files.preview(_write(tmp_path, "a.csv", text.encode()), "csv", {})
    assert preview["detected"]["delimiter"] == delimiter
    assert [c["name"] for c in preview["columns"]] == ["id", "name", "city"]


def test_types_are_classified_and_a_decimal_comma_is_read(tmp_path):
    preview = files.preview(_write(tmp_path, "a.csv", SALES.encode()), "csv", {})
    kinds = {c["name"]: c["kind"] for c in preview["columns"]}
    assert kinds == {"id": "integer", "customer": "text", "amount": "decimal", "day": "date"}
    assert preview["detected"]["decimal"] == ","
    assert preview["rows"][0]["amount"] == 10.5
    assert preview["total_rows"] == 2


def test_a_file_without_header_gets_column_names(tmp_path):
    preview = files.preview(
        _write(tmp_path, "a.csv", b"1,2026-01-01,5\n2,2026-01-02,7\n"), "csv", {}
    )
    assert preview["detected"]["header"] is False
    assert [c["name"] for c in preview["columns"]] == ["column_1", "column_2", "column_3"]


def test_the_person_can_override_what_was_detected(tmp_path):
    path = _write(tmp_path, "a.csv", SALES.encode())
    preview = files.preview(path, "csv", {"header": False, "decimal": "."})
    assert preview["total_rows"] == 3
    assert preview["columns"][0]["name"] == "column_1"


def test_rows_that_cannot_be_read_are_reported_with_their_line(tmp_path):
    path = _write(tmp_path, "a.csv", (SALES + "3;Eva;1;2026-01-04;extra\n").encode())
    preview = files.preview(path, "csv", {})
    assert preview["invalid_rows"] == 1
    assert preview["errors"][0]["line"] == 4


def test_a_formula_like_cell_stays_text(tmp_path):
    preview = files.preview(_write(tmp_path, "a.csv", b"id,note\n1,=SUM(A1:A9)\n"), "csv", {})
    assert preview["rows"][0]["note"] == "=SUM(A1:A9)"


def test_an_unknown_encoding_or_separator_is_said(tmp_path):
    path = _write(tmp_path, "a.csv", SALES.encode())
    with pytest.raises(LandError, match="encoding"):
        files.preview(path, "csv", {"encoding": "klingon"})
    # Codecs that are not text encodings: a 400 saying so, not a 500.
    for codec in ("rot13", "base64", "zlib"):
        with pytest.raises(LandError, match="not a text encoding"):
            files.preview(path, "csv", {"encoding": codec})
    with pytest.raises(LandError, match="separator"):
        files.preview(path, "csv", {"delimiter": "ab"})


def test_bad_rows_stop_an_import_unless_skipped(tmp_path):
    path = _write(tmp_path, "a.csv", (SALES + "3;Eva;1;2026-01-04;extra\n").encode())
    target = tmp_path / "out.parquet"
    with pytest.raises(LandError, match="line 4"):
        files.land_file(path, "csv", {}, target, skip_invalid=False)
    assert not target.exists()
    result = files.land_file(path, "csv", {}, target, skip_invalid=True)
    assert (result["rows"], result["skipped_rows"]) == (2, 1)
    assert pq.read_table(target).num_rows == 2


# ── Excel ───────────────────────────────────────────────────────────────────


def test_sheets_are_listed_and_one_is_chosen(tmp_path):
    path = _xlsx(
        tmp_path,
        Ventas=pd.DataFrame({"store": ["A", "B"], "total": [10.5, 3.0]}),
        Clientes=pd.DataFrame({"name": ["Ana"], "since": pd.to_datetime(["2025-05-01"])}),
    )
    first = files.preview(path, "xlsx", {})
    assert [s["name"] for s in first["sheets"]] == ["Ventas", "Clientes"]
    assert first["options"]["sheet"] == "Ventas"
    assert {c["name"]: c["kind"] for c in first["columns"]} == {
        "store": "text",
        "total": "decimal",
    }
    other = files.preview(path, "xlsx", {"sheet": "Clientes"})
    assert other["columns"][1]["kind"] == "date"  # a midnight timestamp is a date in Excel
    with pytest.raises(LandError, match="no sheet"):
        files.preview(path, "xlsx", {"sheet": "Nope"})


def test_an_excel_import_keeps_the_types(tmp_path):
    path = _xlsx(tmp_path, Data=pd.DataFrame({"n": [1, 2], "x": [0.5, None], "t": ["a", "b"]}))
    target = tmp_path / "out.parquet"
    result = files.land_file(path, "xlsx", {}, target, skip_invalid=False)
    table = pq.read_table(target)
    assert result["rows"] == 2
    assert [str(f.type) for f in table.schema] == ["int64", "double", "string"]


def test_an_xls_workbook_is_read(tmp_path):
    xlwt = pytest.importorskip("xlwt")
    book = xlwt.Workbook()
    sheet = book.add_sheet("Hoja1")
    for col, value in enumerate(["code", "name"]):
        sheet.write(0, col, value)
    sheet.write(1, 0, 7)
    sheet.write(1, 1, "Quito")
    path = tmp_path / "old.xls"
    book.save(str(path))
    preview = files.preview(path, "xls", {})
    assert preview["rows"] == [{"code": 7, "name": "Quito"}]


def test_duplicate_and_empty_headers_get_unique_names(tmp_path):
    frame = pd.DataFrame([[1, 2, 3]], columns=["a", "A", "Unnamed: 2"])
    path = _xlsx(tmp_path, S=frame)
    names = [c["name"] for c in files.preview(path, "xlsx", {})["columns"]]
    assert len(set(n.lower() for n in names)) == 3


def test_a_semicolon_file_with_decimal_commas_and_a_bad_row_keeps_its_separator(tmp_path):
    """DuckDB's sniffer took `,` here: decimal commas split every row in two, regularly,
    while the one bad row broke the `;` pattern (found running the real app)."""
    text = (
        "tienda;dia;pedidos;total\n"
        "Centro;2026-01-02;142;3210,50\nNorte;2026-01-02;98;2004,00\n"
        "Sur;2026-01-02;77;1588,25\nSur;2026-01-03;oops;10,00;extra\n"
    )
    preview = files.preview(_write(tmp_path, "a.csv", text.encode()), "csv", {})
    assert preview["detected"]["delimiter"] == ";" and preview["detected"]["decimal"] == ","
    assert [c["name"] for c in preview["columns"]] == ["tienda", "dia", "pedidos", "total"]
    assert (preview["total_rows"], preview["invalid_rows"]) == (3, 1)
