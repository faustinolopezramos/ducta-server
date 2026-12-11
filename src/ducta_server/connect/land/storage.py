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

Files in storage as a source: a local or network folder (inside the workspace), Amazon
S3, Google Cloud Storage and Azure Data Lake / Blob Storage — through ``pyarrow.fs``, no
other dependency.

It has the shape of :class:`ducta_server.connect.database.BrowsingConnector`, so whatever browses, previews,
samples or lands a database table does the same with files:

* a *schema* is a folder (``""`` the root);
* a *table* is a file, or a **pattern** of files with the same columns
  (``ventas_2026_*.csv``): one dataset made of all of them, in name order.

CSV, TSV, TXT, Excel, Parquet and JSON lines are read. Only reads: nothing is written to
the storage. A custom endpoint (MinIO, Azurite) goes through the network guard.
"""

from __future__ import annotations

import fnmatch
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterator, List, Optional

from ducta.gate.gateway.source_errors import LandError, SourceUnreachable

from ducta_server.connect.land.values import describe, rows_of

KINDS = ("folder", "s3", "gcs", "adls")
#: suffix -> how it is read.
READ_AS = {".csv": "csv", ".tsv": "csv", ".txt": "csv", ".xlsx": "xlsx", ".xls": "xls",
           ".parquet": "parquet", ".json": "json", ".jsonl": "json"}  # fmt: skip
PREVIEW_MAX_ROWS = 500
#: A file larger than this is not downloaded to be previewed (it is still landed).
PREVIEW_MAX_BYTES = 200 * 1024 * 1024


@dataclass
class StorageSpec:
    kind: str
    #: folder: a path inside the workspace; s3/gcs: the bucket; adls: the container.
    location: str = ""
    #: A prefix inside the bucket or container ("" for its root).
    prefix: str = ""
    region: Optional[str] = None
    endpoint: Optional[str] = None
    account_name: Optional[str] = None
    access_key: Optional[str] = field(default=None, repr=False)
    secret_key: Optional[str] = field(default=None, repr=False)
    session_token: Optional[str] = field(default=None, repr=False)
    account_key: Optional[str] = field(default=None, repr=False)
    sas_token: Optional[str] = field(default=None, repr=False)
    access_token: Optional[str] = field(default=None, repr=False)
    anonymous: bool = False
    options: Dict[str, Any] = field(default_factory=dict)

    SECRETS = (
        "access_key",
        "secret_key",
        "session_token",
        "account_key",
        "sas_token",
        "access_token",
    )

    def public(self) -> Dict[str, Any]:
        return {
            k: v for k, v in vars(self).items() if k not in self.SECRETS and v not in (None, {}, "")
        }


def check_storage(spec: StorageSpec, workspace: Path) -> StorageSpec:
    """Validate *spec*; a folder must be inside *workspace*, an endpoint must be safe."""
    if spec.kind not in KINDS:
        raise LandError(f"Unsupported storage '{spec.kind}': choose {', '.join(KINDS)}.")
    if spec.kind == "folder":
        root = Path(workspace).resolve()
        target = (root / (spec.location or ".")).resolve()
        if target != root and root not in target.parents:
            raise LandError("The folder must be inside the workspace.")
        if not target.is_dir():
            raise LandError(f"There is no folder {spec.location or '.'} in the workspace.")
        spec.location = str(target)
        return spec
    if not spec.location:
        raise LandError("Give the bucket or container.")
    if spec.kind == "adls" and not spec.account_name:
        raise LandError("Give the storage account name.")
    if spec.endpoint:
        from urllib.parse import urlparse

        from ducta.gate.gateway.netguard import UnsafeHost, check_host

        host = urlparse(
            spec.endpoint if "://" in spec.endpoint else f"https://{spec.endpoint}"
        ).hostname
        try:
            check_host(str(host))
        except UnsafeHost as e:
            raise LandError(str(e)) from e
    return spec


class StorageConnector:
    """Read-only access to files in storage, shaped like the database connector."""

    def __init__(self, spec: StorageSpec, filesystem: Any = None) -> None:
        self.spec = spec
        self.kind = spec.kind
        self._fs = filesystem

    # ── filesystem ──────────────────────────────────────────────────────

    def fs(self) -> Any:
        if self._fs is None:
            self._fs = self._make_fs()
        return self._fs

    def _make_fs(self) -> Any:
        import pyarrow.fs as pafs

        s = self.spec
        if s.kind == "folder":
            return pafs.SubTreeFileSystem(s.location, pafs.LocalFileSystem())
        if s.kind == "s3":
            fs = pafs.S3FileSystem(access_key=s.access_key, secret_key=s.secret_key,
                                   session_token=s.session_token, region=s.region,
                                   endpoint_override=s.endpoint, anonymous=s.anonymous)  # fmt: skip
        elif s.kind == "gcs":
            fs = pafs.GcsFileSystem(access_token=s.access_token, anonymous=s.anonymous,
                                    endpoint_override=s.endpoint,
                                    credential_token_expiration=None)  # fmt: skip
        else:
            kwargs: Dict[str, Any] = {"account_name": s.account_name}
            if s.account_key:
                kwargs["account_key"] = s.account_key
            if s.sas_token:
                kwargs["sas_token"] = s.sas_token
            if s.endpoint:
                kwargs["blob_storage_authority"] = s.endpoint.split("://")[-1]
                kwargs["blob_storage_scheme"] = (
                    "http" if s.endpoint.startswith("http://") else "https"
                )
            fs = pafs.AzureFileSystem(**kwargs)
        base = "/".join(p.strip("/") for p in (s.location, s.prefix) if p and p.strip("/"))
        return pafs.SubTreeFileSystem(base, fs)

    def close(self) -> None:
        self._fs = None

    def _failed(self, error: Exception) -> SourceUnreachable:
        message = (
            str(error).strip().splitlines()[0][:300] if str(error).strip() else type(error).__name__
        )
        for secret in (
            self.spec.secret_key,
            self.spec.account_key,
            self.spec.sas_token,
            self.spec.access_token,
        ):
            if secret:
                message = message.replace(secret, "***")
        return SourceUnreachable(f"The storage refused the request: {message}")

    def _list(self, folder: str, recursive: bool = False) -> List[Any]:
        import pyarrow.fs as pafs

        try:
            return list(self.fs().get_file_info(pafs.FileSelector(folder or "", recursive=recursive,
                                                                  allow_not_found=False)))  # fmt: skip
        except Exception as e:  # noqa: BLE001 — every backend raises its own errors
            raise self._failed(e) from e

    # ── what a person sees ──────────────────────────────────────────────

    def test(self) -> Dict[str, Any]:
        entries = self._list("")
        return {"ok": True, "server_version": f"{self.kind}: {len(entries)} entries at the root"}

    def list_schemas(self) -> List[str]:
        import pyarrow.fs as pafs

        folders = [
            e.path for e in self._list("", recursive=True) if e.type == pafs.FileType.Directory
        ]
        return [""] + sorted(
            f.strip("/") for f in folders if not any(p.startswith(("_", ".")) for p in f.split("/"))
        )

    def files(self, schema: Optional[str]) -> List[Dict[str, Any]]:
        import pyarrow.fs as pafs

        out = []
        for e in self._list(schema or ""):
            name = PurePosixPath(e.path).name
            if (
                e.type == pafs.FileType.File
                and not name.startswith(("_", "."))
                and PurePosixPath(name).suffix.lower() in READ_AS
            ):
                out.append({"path": e.path, "name": name, "size": e.size})
        return sorted(out, key=lambda f: f["name"])

    def list_tables(self, schema: Optional[str] = None) -> List[Dict[str, str]]:
        """Files, and one pattern for each group of files named alike (``sales_*.csv``)."""
        found = self.files(schema)
        tables = [{"name": f["name"], "kind": "file"} for f in found]
        groups: Dict[str, int] = {}
        for f in found:
            stem, suffix = PurePosixPath(f["name"]).stem, PurePosixPath(f["name"]).suffix
            # Every run of digits (and the separators between them) is what varies:
            # ventas_2026_01 → ventas_*.
            pattern = re.sub(r"\d+(?:[-_.]\d+)*", "*", stem)
            if pattern != stem:
                groups[f"{pattern}{suffix}"] = groups.get(f"{pattern}{suffix}", 0) + 1
        tables += [{"name": p, "kind": "pattern"} for p, n in sorted(groups.items()) if n > 1]
        return tables

    def matching(self, schema: Optional[str], table: str) -> List[Dict[str, Any]]:
        found = [f for f in self.files(schema) if fnmatch.fnmatchcase(f["name"], table)]
        if not found:
            raise LandError(f"No file matches '{table}' here.")
        kinds = {READ_AS[PurePosixPath(f["name"]).suffix.lower()] for f in found}
        if len(kinds) > 1:
            raise LandError(
                f"'{table}' matches files of different kinds ({', '.join(sorted(kinds))})."
            )
        return found

    def _frame(self, path: str) -> Any:
        """One file as a pandas DataFrame (CSV and Excel through Ducta's landing)."""
        import pandas as pd
        import pyarrow.parquet as pq

        kind = READ_AS[PurePosixPath(path).suffix.lower()]
        try:
            with tempfile.TemporaryDirectory(prefix="ducta-storage-") as tmp:
                local = Path(tmp) / PurePosixPath(path).name
                with self.fs().open_input_stream(path) as src, open(local, "wb") as dst:
                    while chunk := src.read(8 * 1024 * 1024):
                        dst.write(chunk)
                if kind == "parquet":
                    return pq.read_table(local).to_pandas()
                if kind == "json":
                    return pd.read_json(local, lines=True)
                from ducta_server.connect.land.files import land_file

                target = Path(tmp) / "out.parquet"
                land_file(local, kind, {}, target)
                return pq.read_table(target).to_pandas()
        except LandError:
            raise
        except Exception as e:  # noqa: BLE001
            raise self._failed(e) from e

    def read_batches(self, schema: Optional[str], table: str, batch_size: int = 50_000,
                     limit: Optional[int] = None) -> Iterator[Any]:  # fmt: skip
        """Every matching file (in name order) as DataFrames of at most *batch_size* rows;
        files of a pattern must share their columns."""
        columns: Optional[List[str]] = None
        left = limit
        for f in self.matching(schema, table):
            frame = self._frame(f["path"])
            if columns is None:
                columns = list(frame.columns)
            elif list(frame.columns) != columns:
                raise LandError(f"{f['name']} has other columns than the first file of '{table}'.")
            for start in range(0, len(frame), batch_size):
                chunk = frame.iloc[start : start + batch_size]
                if left is not None:
                    chunk = chunk.iloc[:left]
                    left -= len(chunk)
                yield chunk
                if left is not None and left <= 0:
                    return

    def preview(self, schema: Optional[str], table: str, limit: int = 50) -> Dict[str, Any]:
        limit = max(1, min(int(limit), PREVIEW_MAX_ROWS))
        found = self.matching(schema, table)
        if found[0].get("size") and found[0]["size"] > PREVIEW_MAX_BYTES:
            raise LandError(f"{found[0]['name']} is too large to preview here; land it instead.")
        frame = self._frame(found[0]["path"])
        return {
            "schema": schema, "table": table, "files": [f["name"] for f in found],
            "columns": describe((str(c), str(t)) for c, t in frame.dtypes.items()),
            "rows": rows_of(frame.head(limit).itertuples(index=False), [str(c) for c in frame.columns]),
            "total_rows": int(len(frame)) if len(found) == 1 else None,
        }  # fmt: skip

    def describe(self, schema: Optional[str], table: str) -> Dict[str, Any]:
        preview = self.preview(schema, table, limit=1)
        return {"schema": schema, "table": table, "columns": preview["columns"], "files": preview["files"],
                "primary_key": [], "foreign_keys": [], "comment": None}  # fmt: skip
