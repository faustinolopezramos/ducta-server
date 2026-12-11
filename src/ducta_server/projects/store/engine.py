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

Which engine a project can run on: Ducta's pandas engine (no JVM) or Spark.

:func:`advise_engine` reads the project as Ducta resolves it, so the advice is exactly
what Ducta can do:

* **pandas** when every dataset is a local file in a format the pandas engine reads
  (:data:`ducta.gate.pandas_io.READERS`), no node ingests from a database, and the data
  on disk stays under ``DUCTA_PANDAS_MAX_MB`` (1024 by default);
* **Spark** otherwise, with every reason.

:func:`set_engine` writes ``settings.engine``. Neither changes a project on its own
initiative: deciding *when* to switch is the caller's (a tool, a person).
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

THRESHOLD_ENV = "DUCTA_PANDAS_MAX_MB"
DEFAULT_THRESHOLD_MB = 1024


def threshold_bytes() -> int:
    """The data size above which pandas is not advised (``DUCTA_PANDAS_MAX_MB``)."""
    raw = os.environ.get(THRESHOLD_ENV, "").strip()
    try:
        mb = int(raw) if raw else DEFAULT_THRESHOLD_MB
    except ValueError:
        mb = DEFAULT_THRESHOLD_MB
    return max(1, mb) * 1024 * 1024


def _size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    if not path.is_dir():
        return 0
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def _field(entry: Any, name: str) -> Any:
    return entry.get(name) if isinstance(entry, dict) else getattr(entry, name, None)


def _store(project_root: Path) -> Any:
    from ducta_server.projects.store.store import V2ProjectStore

    store = V2ProjectStore.detect(Path(project_root))
    if store is None:
        raise ValueError(f"{project_root} is not a Ducta project")
    return store


def pandas_formats() -> List[str]:
    """The dataset formats Ducta's pandas engine reads."""
    from ducta.gate.pandas_io import READERS

    return sorted(READERS)


def advise_engine(project_root: Path) -> Dict[str, Any]:
    """The engine *project_root* should run on, why, and what it runs on now.

    Keys: ``recommended`` and ``current`` (``pandas`` | ``spark``), ``chosen_explicitly``,
    ``reasons``, ``data_bytes``, ``threshold_bytes``, ``has_pipelines`` and ``ready``
    (whether each engine's packages are installed here).
    """
    root = Path(project_root)
    store = _store(root)
    project = store.project()
    chosen: Optional[str] = (project.project.settings or {}).get("engine")
    readable = {f.lower() for f in pandas_formats()} | {"xlsx", "xls"}
    reasons: List[str] = []
    total = 0
    for name, entry in sorted((project.catalog or {}).items()):
        fmt = str(_field(entry, "format") or "").lower()
        path = _field(entry, "path")
        if _field(entry, "engine") == "spark":
            reasons.append(f"{name} is set to run on Spark")
        if _field(entry, "table") or fmt in ("jdbc", "delta"):
            reasons.append(f"{name} is a {fmt or 'catalog'} table, which only Spark reads")
            continue
        if fmt and fmt not in readable:
            reasons.append(f"{name} is {fmt}, which only Spark reads")
        if path and "://" in str(path):
            reasons.append(f"{name} is in remote storage ({str(path).split('://')[0]})")
            continue
        if path:
            total += _size(root / str(path))
    for node_name, node in sorted((store.nodes() or {}).items()):
        if _field(node, "kind") == "ingest":
            reasons.append(f"node {node_name} ingests from a database")
    limit = threshold_bytes()
    if total > limit:
        reasons.append(
            f"the data on disk ({total / 1024**2:,.0f} MB) is over the pandas limit "
            f"({limit / 1024**2:,.0f} MB, {THRESHOLD_ENV})"
        )
    recommended = "spark" if reasons else "pandas"
    if not reasons:
        reasons.append(
            f"every dataset is a local file and the data ({total / 1024**2:,.1f} MB) fits in "
            "memory: no Java or Spark needed"
        )
    return {
        "recommended": recommended,
        "current": chosen or "spark",
        "chosen_explicitly": chosen is not None,
        "reasons": reasons,
        "data_bytes": total,
        "threshold_bytes": limit,
        "has_pipelines": bool(store.pipelines()),
        "ready": {
            "pandas": importlib.util.find_spec("pyarrow") is not None,
            "spark": importlib.util.find_spec("pyspark") is not None,
        },
    }


def set_engine(project_root: Path, engine: str) -> Dict[str, Any]:
    """Write ``settings.engine`` (validated, comments kept); returns the new advice."""
    from ducta.gate.factories import ENGINES

    if engine not in ENGINES:
        raise ValueError(f"Unknown engine '{engine}': use {' or '.join(ENGINES)}")
    _store(Path(project_root)).set_setting("engine", engine, f"settings: engine = {engine}")
    return advise_engine(project_root)
