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

Uploads: whether a file a person sends may be opened at all (its name, extension,
signature, size, macros, ZIP bombs). Reading it, previewing it and landing it as
Parquet are Ducta's (:mod:`ducta_server.connect.land.files`); :func:`preview` and :func:`import_to` call
it and label the columns for the interface.
"""

from __future__ import annotations

import codecs
import os
import zipfile
from pathlib import Path
from typing import Any, Dict

from ducta_server.connect.errors import FileRejected, FileTooLarge

MB = 1024 * 1024

#: extension -> how it is read.
ALLOWED = {".csv": "csv", ".tsv": "csv", ".txt": "csv", ".xlsx": "xlsx", ".xls": "xls"}
#: Workbooks that can carry macros: never accepted.
MACRO_EXTENSIONS = {".xlsm", ".xltm", ".xlam", ".xlsb"}

XLSX_MAGIC = b"PK\x03\x04"
XLS_MAGIC = bytes.fromhex("d0cf11e0a1b11ae1")
#: Signatures of files that are not text, whatever their extension says.
_BINARY_MAGICS = (XLSX_MAGIC, XLS_MAGIC, b"MZ", b"\x7fELF", b"%PDF", b"\xca\xfe\xba\xbe",
                  b"\xcf\xfa\xed\xfe", b"\x1f\x8b", b"7z\xbc\xaf", b"Rar!")  # fmt: skip

#: An .xlsx unpacks to at most this much, and at most this many times its size.
XLSX_MAX_UNPACKED = 512 * MB
XLSX_MAX_RATIO = 200
XLSX_MAX_MEMBERS = 10_000


def _limit_mb(variable: str, default: int) -> int:
    try:
        value = int(os.environ.get(variable, default))
    except ValueError:
        value = default
    return max(1, min(value, 4096)) * MB


def max_upload_bytes() -> int:
    """The largest upload accepted (``DUCTA_UPLOAD_MAX_MB``, default 200 MB)."""
    return _limit_mb("DUCTA_UPLOAD_MAX_MB", 200)


def max_excel_bytes() -> int:
    """The largest workbook read (``DUCTA_EXCEL_MAX_MB``, default 50 MB): it is read whole."""
    return _limit_mb("DUCTA_EXCEL_MAX_MB", 50)


def clean_filename(filename: str) -> str:
    """The file's own name, without any folder a client put in front of it."""
    name = Path(str(filename or "").replace("\\", "/")).name.strip()
    if not name or name in (".", "..") or len(name) > 200 or any(ord(c) < 32 for c in name):
        raise FileRejected("Give the file a name of up to 200 characters.")
    return name


def kind_for(filename: str) -> str:
    """``csv``, ``xlsx`` or ``xls``, from the extension; anything else is refused."""
    suffix = Path(filename).suffix.lower()
    if suffix in MACRO_EXTENSIONS:
        raise FileRejected(
            f"{suffix} workbooks can contain macros and are not accepted: save it as .xlsx."
        )
    if suffix not in ALLOWED:
        raise FileRejected(
            f"'{suffix or filename}' files are not supported: upload a CSV (.csv, .tsv, .txt) "
            "or an Excel workbook (.xlsx, .xls)."
        )
    return ALLOWED[suffix]


def check_content(path: Path, kind: str) -> None:
    """Refuse a file whose content is not what its extension says, or is unsafe to open."""
    size = path.stat().st_size
    if size == 0:
        raise FileRejected("The file is empty.")
    with path.open("rb") as f:
        head = f.read(64 * 1024)
    if kind in ("xlsx", "xls") and size > max_excel_bytes():
        raise FileTooLarge(
            f"Excel files of up to {max_excel_bytes() // MB} MB are read; this one has "
            f"{size // MB} MB. Save the sheet as CSV to import it."
        )
    if kind == "xlsx":
        if not head.startswith(XLSX_MAGIC):
            raise FileRejected("This is not an .xlsx workbook (its content says otherwise).")
        _check_xlsx_archive(path)
    elif kind == "xls":
        if not head.startswith(XLS_MAGIC):
            raise FileRejected("This is not an .xls workbook (its content says otherwise).")
    else:
        utf16 = head.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
        if head.startswith(_BINARY_MAGICS) or (b"\x00" in head and not utf16):
            raise FileRejected("This is not a text (CSV) file: its content is binary.")


def _check_xlsx_archive(path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            members = archive.infolist()
            names = {m.filename.lower() for m in members}
            types = archive.read("[Content_Types].xml") if "[content_types].xml" in names else b""
    except (zipfile.BadZipFile, KeyError, OSError) as e:
        raise FileRejected("The workbook is damaged and cannot be opened.") from e
    if any(n.endswith("vbaproject.bin") for n in names) or b"macroenabled" in types.lower():
        raise FileRejected("The workbook contains macros and is not accepted: save it as .xlsx.")
    if len(members) > XLSX_MAX_MEMBERS:
        raise FileRejected("The workbook has too many parts to be a spreadsheet.")
    unpacked = sum(m.file_size for m in members)
    packed = max(1, sum(m.compress_size for m in members))
    if unpacked > XLSX_MAX_UNPACKED or unpacked / packed > XLSX_MAX_RATIO:
        raise FileRejected("The workbook expands to far more than its size: it is refused.")


def preview(path: Path, kind: str, options: Dict[str, Any], limit: int = 50) -> Dict[str, Any]:
    """Ducta's preview of the upload, with column labels."""
    from ducta_server.connect.columns import labelled
    from ducta_server.connect.land.files import preview as land_preview

    return dict(labelled(land_preview(path, kind, options, limit)))


def import_to(
    path: Path, kind: str, options: Dict[str, Any], target: Path, skip_invalid: bool
) -> Dict[str, Any]:
    """Land the upload as Parquet at *target*, through Ducta."""
    from ducta_server.connect.land.files import land_file

    return land_file(path, kind, options, target, skip_invalid)
