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
under the License.SPDX-License-Identifier: Apache-2.0

Incorporate a source into a Ducta project: Parquet under ``<paths.input>/sources/``,
declared in the catalog as ``sources.<source>`` (a file) or ``sources.<source>.<table>``
(a database table), so every Ducta tool sees it like any other dataset.

A re-import replaces the data in one step (written next to it, then swapped); the
catalog entry is added once and kept. The project's ``.gitignore`` gets the imported
data and the upload quarantine, so neither is committed by accident.
"""

from __future__ import annotations

import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from ducta_server.connect.columns import describe
from ducta_server.connect.errors import CONNECT_ERRORS, ConnectError
from ducta_server.engine.edit import V2ProjectStore

UPLOADS_DIR = ".ducta/uploads"
IGNORED = ("data/sources/", ".ducta/uploads/")
_SLUG = re.compile(r"[^a-z0-9]+")


def slugify(name: str, taken: Iterable[str] = ()) -> str:
    """An identifier for *name* (``Ventas 2024.xlsx`` → ``ventas_2024``), not in *taken*."""
    stem = re.sub(r"\.(csv|tsv|txt|xlsx|xls)$", "", str(name).strip(), flags=re.I)
    slug = _SLUG.sub("_", stem.lower()).strip("_")[:40] or "source"
    if not slug[0].isalpha():
        slug = f"s_{slug}"[:40]
    used = set(taken)
    candidate, k = slug, 2
    while candidate in used:
        candidate, k = f"{slug}_{k}", k + 1
    return candidate


def store_for(project_root: Path) -> V2ProjectStore:
    store = V2ProjectStore.detect(project_root)
    if store is None:
        raise ConnectError("This folder is not a Ducta project.", status=404)
    return store


def data_root(project_root: Path, store: V2ProjectStore) -> Path:
    """Where imported data goes: ``<paths.input>/sources`` when local, else ``data/sources``."""
    base = str(store.project().project.paths.input or "data")
    if "://" in base:
        base = "data"
    root = (project_root / base).resolve()
    project = project_root.resolve()
    if root != project and project not in root.parents:
        root = project / "data"
    return root / "sources"


def ensure_ignored(project_root: Path) -> None:
    """Add the imported data and the uploads to the project's ``.gitignore``."""
    path = project_root / ".gitignore"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    lines = text.splitlines()
    missing = [entry for entry in IGNORED if entry not in lines]
    if not missing:
        return
    block = "\n# ducta-server CONNECT: imported data and uploads (never committed)\n" + "\n".join(
        missing
    )
    path.write_text(text.rstrip("\n") + ("\n" if text else "") + block + "\n", encoding="utf-8")


def write_dataset(target_dir: Path, write: Callable[[Path], Dict[str, Any]]) -> Dict[str, Any]:
    """Run *write* into a fresh folder next to *target_dir*, then swap it in."""
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = target_dir.with_name(f".{target_dir.name}.{uuid.uuid4().hex[:8]}")
    staging.mkdir()
    try:
        result = write(staging / "part-0.parquet")
        old = target_dir.with_name(f".{target_dir.name}.old.{uuid.uuid4().hex[:8]}")
        if target_dir.exists():
            os.replace(target_dir, old)
        os.replace(staging, target_dir)
        shutil.rmtree(old, ignore_errors=True)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return result


def parquet_columns(directory: Path) -> List[Dict[str, str]]:
    import pyarrow.parquet as pq

    schema = pq.read_schema(str(directory / "part-0.parquet"))
    return describe((f.name, f.type) for f in schema)


def declare(
    project_root: Path,
    store: V2ProjectStore,
    dataset: str,
    directory: Path,
    *,
    description: Optional[str],
    owner: Optional[str],
    origin: Dict[str, Any],
) -> bool:
    """Declare *dataset* (Parquet in *directory*) in the catalog; False when it already is."""
    relative = directory.resolve().relative_to(project_root.resolve()).as_posix()
    metadata: Dict[str, Any] = {"tags": ["imported"], "imported_from": origin}
    if owner:
        metadata["owner"] = owner
    entry: Dict[str, Any] = {"format": "parquet", "path": relative, "metadata": metadata}
    if description:
        entry["description"] = description
    return bool(store.add_datasets({dataset: entry}, message=f"connect: declare {dataset}"))


def now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def import_file(
    project_root: Path,
    upload: Path,
    kind: str,
    options: Dict[str, Any],
    *,
    slug: str,
    description: Optional[str],
    owner: Optional[str],
    skip_invalid: bool,
) -> Dict[str, Any]:
    """The upload as ``sources.<slug>``; returns what the source records."""
    from ducta_server.connect import files

    store = store_for(project_root)
    directory = data_root(project_root, store) / slug
    result = write_dataset(
        directory, lambda target: files.import_to(upload, kind, options, target, skip_invalid)
    )
    dataset = f"sources.{slug}"
    origin = {"kind": "file", "file": upload.name, "imported_at": now(), "rows": result["rows"]}
    declare(
        project_root, store, dataset, directory, description=description, owner=owner, origin=origin
    )
    ensure_ignored(project_root)
    return {
        "datasets": [dataset],
        "rows": result["rows"],
        "skipped_rows": result["skipped_rows"],
        "options": result["options"],
        "columns": parquet_columns(directory),
        "imported_at": origin["imported_at"],
    }


def _declared(connector: Any, schema: Optional[str], table: str) -> Dict[str, Any]:
    """The table's declared keys, for discovery (ADR 0003 §6); none when it cannot say."""
    describe_table = getattr(connector, "describe", None)
    if describe_table is None:
        return {"primary_key": [], "foreign_keys": []}
    try:
        found = describe_table(schema, table)
    except CONNECT_ERRORS:
        return {"primary_key": [], "foreign_keys": []}
    return {
        "primary_key": found.get("primary_key") or [],
        "foreign_keys": found.get("foreign_keys") or [],
    }


def import_tables(
    project_root: Path,
    connector: Any,
    tables: List[Dict[str, Optional[str]]],
    *,
    slug: str,
    description: Optional[str],
    owner: Optional[str],
) -> Dict[str, Any]:
    """Each ``{"schema", "table"}`` as ``sources.<slug>.<table>``."""

    store = store_for(project_root)
    taken: List[str] = []
    imported: List[Dict[str, Any]] = []
    for item in tables:
        schema, table = item.get("schema"), str(item["table"])
        leaf = slugify(
            table if not schema or schema in ("public", "dbo", "main") else f"{schema}_{table}",
            taken,
        )
        taken.append(leaf)
        directory = data_root(project_root, store) / slug / leaf

        def write(
            target: Path, schema: Optional[str] = schema, table: str = table
        ) -> Dict[str, Any]:
            from ducta_server.connect.land.tables import table_to_parquet

            return table_to_parquet(connector, schema, table, target)

        result = write_dataset(directory, write)
        dataset = f"sources.{slug}.{leaf}"
        keys = _declared(connector, schema, table)
        origin = {"kind": connector.spec.kind, "schema": schema, "table": table,
                  "imported_at": now(), "rows": result["rows"]}  # fmt: skip
        declare(
            project_root,
            store,
            dataset,
            directory,
            description=description,
            owner=owner,
            origin=origin,
        )
        imported.append({"dataset": dataset, "schema": schema, "table": table, "rows": result["rows"],
                         "columns": parquet_columns(directory), "keys": keys})  # fmt: skip
    ensure_ignored(project_root)
    return {
        "datasets": [i["dataset"] for i in imported],
        "tables": imported,
        "rows": sum(i["rows"] for i in imported),
        "imported_at": now(),
    }
