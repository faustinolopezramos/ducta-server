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

Landing a file as a dataset: CSV (DuckDB: dialect sniffed, rows that cannot be read
reported with their line) and Excel (python-calamine: saved values, formulas never
evaluated, macros never run), previewed and written as Parquet. Nothing here needs Spark
(``pip install ducta-server``).

Whether an uploaded file may be opened at all (its size, its signature, macros, ZIP
bombs) is the caller's to check first: this module reads files it is given.
"""

from __future__ import annotations

import codecs
import datetime as _dt
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ducta.gate.gateway.source_errors import FileNotReadable, LandError

from ducta_server.connect.land.values import describe, rows_of, unique_names

#: The separators offered to a person (any other single character may be given).
DELIMITERS = (",", ";", "\t", "|")


# ── CSV ─────────────────────────────────────────────────────────────────────


@dataclass
class CsvOptions:
    encoding: Optional[str] = None
    delimiter: Optional[str] = None
    header: Optional[bool] = None
    #: "." or "," — "," for files written with a decimal comma (``10,5``).
    decimal: Optional[str] = None


def detect_encoding(path: Path) -> str:
    """The text encoding: a byte-order mark, else UTF-8 if it decodes, else the best guess."""
    with path.open("rb") as f:
        sample = f.read(1024 * 1024)
    if sample.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    if sample.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return "utf-16"
    try:
        codecs.getincrementaldecoder("utf-8")().decode(sample, final=False)
        return "utf-8"
    except UnicodeDecodeError:
        pass
    # Not UTF-8: most business files are then Windows "Western" (cp1252, a superset of
    # latin-1's letters). Short samples make statistical guessers pick a neighbour
    # (cp1250 turns "niño" into "nińo"), so cp1252 is tried first; the person can pick
    # another encoding in the preview.
    try:
        sample.decode("cp1252")
        return "cp1252"
    except UnicodeDecodeError:
        pass
    from charset_normalizer import from_bytes

    best = from_bytes(sample).best()
    return codecs.lookup(best.encoding).name if best is not None else "latin-1"


def _encoding(name: str) -> str:
    """*name*'s canonical spelling; refused unless it is a text encoding (``rot13``,
    ``base64``, ``zlib``… are codecs too, but not ones a file is written in)."""
    try:
        info = codecs.lookup(name)
    except LookupError as e:
        raise LandError(f"Unknown text encoding '{name}'.") from e
    if not getattr(info, "_is_text_encoding", True):
        raise LandError(f"'{name}' is not a text encoding: choose one such as utf-8 or latin-1.")
    return info.name


def _utf8_copy(path: Path, encoding: str) -> Path:
    """*path* as UTF-8 (what DuckDB reads), written once next to it."""
    if encoding == "utf-8":
        return path
    target = path.with_name(f".utf8-{encoding}.csv")
    if target.exists():
        return target
    tmp = target.with_suffix(".tmp")
    try:
        with (
            path.open("r", encoding=encoding, newline="") as src,
            tmp.open("w", encoding="utf-8", newline="") as dst,
        ):
            while chunk := src.read(1024 * 1024):
                dst.write(chunk)
    except UnicodeDecodeError as e:
        tmp.unlink(missing_ok=True)
        raise LandError(
            f"The file is not valid {encoding} text (byte {e.start}): choose another encoding."
        ) from e
    except LookupError as e:  # not a text encoding after all
        tmp.unlink(missing_ok=True)
        raise LandError(f"'{encoding}' is not a text encoding: choose another one.") from e
    os.replace(tmp, target)
    return target


def _duckdb() -> Any:
    import duckdb

    con = duckdb.connect()
    con.execute("SET threads TO 2")
    con.execute("SET memory_limit = '1GB'")
    return con


def _sniff(utf8: Path) -> Tuple[str, bool]:
    con = _duckdb()
    try:
        row = con.execute(
            "SELECT Delimiter, HasHeader FROM sniff_csv(?, sample_size = 20480)", [str(utf8)]
        ).fetchone()
    except Exception:  # noqa: BLE001 — the sniffer gives up on odd files; defaults apply
        row = None
    finally:
        con.close()
    if not row:
        return ",", True
    return (row[0] or ","), bool(row[1])


def _delimiter_guess(utf8: Path) -> Optional[str]:
    """The separator the first lines agree on, or None when they do not say clearly.

    DuckDB's sniffer picks ``,`` for ``a;b;10,5`` files once one row breaks the ``;``
    pattern (decimal commas split every row in two, regularly). Here a candidate wins
    when most lines have the same number of fields, the header has that number too,
    and it makes more than one column.
    """
    import csv
    import itertools
    from collections import Counter

    with utf8.open(encoding="utf-8", newline="") as f:
        lines = [line for line in itertools.islice(f, 200) if line.strip()]
    if len(lines) < 2:
        return None
    best: Optional[Tuple[float, str]] = None
    for candidate in DELIMITERS:
        counts = [len(row) for row in csv.reader(lines, delimiter=candidate)]
        mode, hits = Counter(counts).most_common(1)[0]
        if mode < 2:
            continue
        score = hits / len(counts) + (0.5 if counts[0] == mode else 0.0) + min(mode, 50) / 1000
        if best is None or score > best[0]:
            best = (score, candidate)
    return best[1] if best and best[0] >= 1.2 else None


def _looks_like_value(cell: str) -> bool:
    """A number or a date — what a header cell is not."""
    text = cell.strip().replace(" ", "")
    if not text:
        return False
    for candidate in (text, text.replace(",", "."), text.replace(".", "").replace(",", ".")):
        try:
            float(candidate)
            return True
        except ValueError:
            pass
    try:
        _dt.date.fromisoformat(text[:10])
        return True
    except ValueError:
        return False


_DECIMAL_COMMA = __import__("re").compile(r"^-?\d{1,3}(\.\d{3})*,\d+$|^-?\d+,\d+$")


def _decimal_guess(utf8: Path, delimiter: str) -> str:
    """ "," when the separator is not a comma and numbers are written ``10,5``."""
    import csv
    import itertools

    if delimiter == ",":
        return "."
    with utf8.open(encoding="utf-8", newline="") as f:
        rows = list(itertools.islice(csv.reader(f, delimiter=delimiter), 200))
    cells = [c.strip() for row in rows[1:] for c in row]
    return "," if any(_DECIMAL_COMMA.match(c) for c in cells) else "."


def _header_guess(utf8: Path, delimiter: str) -> bool:
    """The first row is a header when its cells are distinct words and the rows under
    it hold numbers or dates. Backs the sniffer up, which gives up when one row is bad."""
    import csv
    import itertools

    if delimiter == "\\t":
        delimiter = "\t"
    with utf8.open(encoding="utf-8", newline="") as f:
        rows = list(itertools.islice(csv.reader(f, delimiter=delimiter), 50))
    if len(rows) < 2:
        return False
    first = [c.strip() for c in rows[0]]
    if not all(first) or len(set(first)) != len(first) or any(map(_looks_like_value, first)):
        return False
    return any(_looks_like_value(c) for row in rows[1:] for c in row)


def _check_delimiter(delimiter: str) -> str:
    if delimiter == "\\t":
        delimiter = "\t"
    if (
        len(delimiter) != 1
        or delimiter in '\r\n"'
        or not (delimiter.isprintable() or delimiter == "\t")
    ):
        raise LandError("The separator must be one character, such as , ; | or a tab.")
    return delimiter


def _csv_plan(path: Path, options: CsvOptions) -> Tuple[Path, Dict[str, Any], Dict[str, Any]]:
    """``(utf-8 file, detected, effective options)``."""
    detected_encoding = detect_encoding(path)
    encoding = _encoding(options.encoding) if options.encoding else detected_encoding
    utf8 = _utf8_copy(path, encoding)
    delimiter, header = _sniff(utf8)
    delimiter = _delimiter_guess(utf8) or delimiter
    header = header or _header_guess(utf8, options.delimiter or delimiter)
    chosen = _check_delimiter(options.delimiter) if options.delimiter else delimiter
    decimal = _decimal_guess(utf8, chosen)
    detected = {"encoding": detected_encoding, "delimiter": delimiter, "header": header,
                "decimal": decimal}  # fmt: skip
    if options.decimal not in (None, ".", ","):
        raise LandError("The decimal separator is '.' or ','.")
    effective = {
        "encoding": encoding,
        "delimiter": chosen,
        "header": header if options.header is None else bool(options.header),
        "decimal": options.decimal or decimal,
    }
    return utf8, detected, effective


def _read_csv(con: Any, utf8: Path, effective: Dict[str, Any]) -> Tuple[str, List[Any], List[str]]:
    """``(SELECT …, parameters, column names)``: every column renamed to a clean name."""
    source = (
        "read_csv(?, delim = ?, header = ?, quote = '\"', escape = '\"', "
        "decimal_separator = ?, sample_size = -1, store_rejects = true)"
    )
    params = [str(utf8), effective["delimiter"], effective["header"], effective["decimal"]]
    described = con.execute(f"DESCRIBE SELECT * FROM {source}", params).fetchall()
    raw = [d[0] for d in described]
    if not effective["header"]:
        raw = [f"column_{i}" for i in range(1, len(raw) + 1)]
    names = unique_names(raw)
    columns = ", ".join(
        f'"{d[0].replace(chr(34), chr(34) * 2)}" AS "{n.replace(chr(34), chr(34) * 2)}"'
        for d, n in zip(described, names, strict=False)
    )
    return f"SELECT {columns} FROM {source}", params, names


def _rejects(con: Any, limit: int = 50) -> Tuple[int, List[Dict[str, Any]]]:
    try:
        total = con.execute("SELECT count(DISTINCT line) FROM reject_errors").fetchone()[0]
        rows = con.execute(
            "SELECT line, string_agg(error_message, '; ') FROM reject_errors "
            "GROUP BY line ORDER BY line LIMIT ?",
            [limit],
        ).fetchall()
    except Exception:  # noqa: BLE001 — no table: nothing was rejected
        return 0, []
    return int(total), [{"line": int(line), "message": str(msg)} for line, msg in rows]


def preview_csv(path: Path, options: CsvOptions, limit: int = 50) -> Dict[str, Any]:
    utf8, detected, effective = _csv_plan(path, options)
    con = _duckdb()
    try:
        select, params, names = _read_csv(con, utf8, effective)
        # fetchall: DuckDB records the rejected rows only once the scan is consumed.
        total = con.execute(f"SELECT count(*) FROM ({select})", params).fetchall()[0][0]
        invalid, errors = _rejects(con)
        types = con.execute(f"DESCRIBE {select}", params).fetchall()
        rows = con.execute(f"{select} LIMIT ?", [*params, limit]).fetchall()
    except LandError:
        raise
    except Exception as e:  # noqa: BLE001 — DuckDB's message is the most precise one
        raise LandError(f"The file cannot be read as CSV: {_first_line(e)}") from e
    finally:
        con.close()
    return {
        "kind": "csv",
        "detected": detected,
        "options": {**effective},
        "columns": describe((t[0], t[1]) for t in types),
        "rows": rows_of(rows, names),
        "total_rows": int(total),
        "invalid_rows": invalid,
        "errors": errors,
    }


def import_csv(path: Path, options: CsvOptions, target: Path, skip_invalid: bool) -> Dict[str, Any]:
    """Write the CSV to *target* (a Parquet file). Rows that cannot be read stop the
    import unless *skip_invalid*."""
    utf8, _, effective = _csv_plan(path, options)
    con = _duckdb()
    try:
        select, params, _ = _read_csv(con, utf8, effective)
        con.execute(f"COPY ({select}) TO '{_sql_path(target)}' (FORMAT parquet)", params)
        invalid, errors = _rejects(con, limit=5)
        rows = con.execute("SELECT count(*) FROM read_parquet(?)", [str(target)]).fetchone()[0]
    except Exception as e:  # noqa: BLE001
        target.unlink(missing_ok=True)
        raise LandError(f"The file cannot be imported: {_first_line(e)}") from e
    finally:
        con.close()
    if invalid and not skip_invalid:
        target.unlink(missing_ok=True)
        first = errors[0] if errors else {"line": "?", "message": ""}
        raise LandError(
            f"{invalid} row(s) could not be read (line {first['line']}: {first['message']}). "
            "Fix the file, or import it skipping those rows."
        )
    return {"rows": int(rows), "skipped_rows": int(invalid), "options": effective}


def _sql_path(path: Path) -> str:
    return str(path).replace("'", "''")


def _first_line(error: Exception) -> str:
    text = str(error).strip().splitlines()
    return text[0][:300] if text else type(error).__name__


# ── Excel ───────────────────────────────────────────────────────────────────


@dataclass
class ExcelOptions:
    sheet: Optional[str] = None
    header: Optional[bool] = None


def _workbook(path: Path) -> Any:
    from python_calamine import CalamineWorkbook

    try:
        return CalamineWorkbook.from_path(str(path))
    except Exception as e:  # noqa: BLE001 — calamine's own error type varies by version
        raise FileNotReadable(f"The workbook cannot be opened: {_first_line(e)}") from e


def sheets(path: Path) -> List[Dict[str, Any]]:
    """The workbook's sheets, in order, and whether each is visible."""
    workbook = _workbook(path)
    return [
        {"name": m.name, "visible": str(m.visible).endswith("Visible")}
        for m in workbook.sheets_metadata
    ]


def _looks_like_header(rows: List[List[Any]]) -> bool:
    """The first row is a header when all its cells are text and a later row is not."""
    if not rows:
        return False
    first = [c for c in rows[0] if c not in ("", None)]
    if not first or not all(isinstance(c, str) for c in first):
        return False
    if len(rows) == 1:
        return True
    later = [c for row in rows[1:20] for c in row if c not in ("", None)]
    return any(not isinstance(c, str) for c in later) or len(set(first)) == len(first)


def _column_values(values: List[Any]) -> Tuple[List[Any], str]:
    """A column's values with one type for all of them, and that type's name."""
    present = [v for v in values if v not in ("", None)]
    cells = [None if v in ("", None) else v for v in values]
    if not present:
        return cells, "VARCHAR"
    if all(isinstance(v, bool) for v in present):
        return cells, "BOOLEAN"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in present):
        if all(float(v).is_integer() for v in present):
            return [None if v is None else int(v) for v in cells], "BIGINT"
        return [None if v is None else float(v) for v in cells], "DOUBLE"
    if all(isinstance(v, _dt.datetime) for v in present):
        return cells, "TIMESTAMP"
    if all(isinstance(v, _dt.date) and not isinstance(v, _dt.datetime) for v in present):
        return cells, "DATE"
    return [None if v is None else _text(v) for v in cells], "VARCHAR"


def _text(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (_dt.date, _dt.time)):
        return value.isoformat()
    return str(value)


def _excel_table(path: Path, options: ExcelOptions) -> Dict[str, Any]:
    workbook = _workbook(path)
    available = sheets(path)
    names = [s["name"] for s in available]
    if not names:
        raise FileNotReadable("The workbook has no sheets.")
    visible = [s["name"] for s in available if s["visible"]] or names
    sheet = options.sheet or visible[0]
    if sheet not in names:
        raise LandError(f"There is no sheet '{sheet}' in this workbook.")
    rows = workbook.get_sheet_by_name(sheet).to_python(skip_empty_area=True)
    rows = [list(r) for r in rows if any(c not in ("", None) for c in r)]
    detected_header = _looks_like_header(rows)
    header = detected_header if options.header is None else bool(options.header)
    width = max((len(r) for r in rows), default=0)
    rows = [r + [None] * (width - len(r)) for r in rows]
    if header and rows:
        columns = unique_names(rows[0])
        data = rows[1:]
    else:
        columns = [f"column_{i}" for i in range(1, width + 1)]
        data = rows
    typed = [_column_values([r[i] for r in data]) for i in range(width)]
    return {
        "sheets": available,
        "detected": {"sheet": visible[0], "header": detected_header},
        "options": {"sheet": sheet, "header": header},
        "names": columns,
        "types": [t for _, t in typed],
        "columns_data": [values for values, _ in typed],
        "total_rows": len(data),
    }


def preview_excel(path: Path, options: ExcelOptions, limit: int = 50) -> Dict[str, Any]:
    table = _excel_table(path, options)
    names = table["names"]
    records = list(zip(*[c[:limit] for c in table["columns_data"]], strict=False)) if names else []
    return {
        "kind": "excel",
        "sheets": table["sheets"],
        "detected": table["detected"],
        "options": table["options"],
        "columns": describe(zip(names, table["types"], strict=False)),
        "rows": rows_of(records, names),
        "total_rows": table["total_rows"],
        "invalid_rows": 0,
        "errors": [],
    }


_ARROW_TYPES = {"BIGINT": "int64", "DOUBLE": "float64", "BOOLEAN": "bool_",
                "TIMESTAMP": "timestamp", "DATE": "date32", "VARCHAR": "string"}  # fmt: skip


def import_excel(path: Path, options: ExcelOptions, target: Path) -> Dict[str, Any]:
    import pyarrow as pa
    import pyarrow.parquet as pq

    table = _excel_table(path, options)
    arrays = []
    for values, type_name in zip(table["columns_data"], table["types"], strict=False):
        kind = _ARROW_TYPES[type_name]
        arrow_type = pa.timestamp("us") if kind == "timestamp" else getattr(pa, kind)()
        arrays.append(pa.array(values, type=arrow_type))
    pq.write_table(pa.Table.from_arrays(arrays, names=table["names"]), str(target))
    return {"rows": table["total_rows"], "skipped_rows": 0, "options": table["options"]}


# ── one entry point ─────────────────────────────────────────────────────────


def preview(path: Path, kind: str, options: Dict[str, Any], limit: int = 50) -> Dict[str, Any]:
    if kind == "csv":
        return preview_csv(path, CsvOptions(**_only(options, CsvOptions)), limit)
    return preview_excel(path, ExcelOptions(**_only(options, ExcelOptions)), limit)


def land_file(
    path: Path, kind: str, options: Dict[str, Any], target: Path, skip_invalid: bool = False
) -> Dict[str, Any]:
    """Write the CSV or Excel file at *path* as Parquet at *target*; ``kind`` is ``csv``,
    ``xlsx`` or ``xls``. Returns rows written, rows skipped and the options used."""
    if kind == "csv":
        return import_csv(path, CsvOptions(**_only(options, CsvOptions)), target, skip_invalid)
    return import_excel(path, ExcelOptions(**_only(options, ExcelOptions)), target)


def _only(options: Dict[str, Any], cls: Any) -> Dict[str, Any]:
    fields = asdict(cls())
    return {k: v for k, v in (options or {}).items() if k in fields and v is not None}


preview_file = preview

__all__ = [
    "preview_file",
    "DELIMITERS", "CsvOptions", "ExcelOptions", "detect_encoding", "land_file", "preview",
    "sheets",
]  # fmt: skip
