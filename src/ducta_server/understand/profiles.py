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


Profile a project's dataset: Ducta's ``profile_dataset`` on what :mod:`.reader` reads.

The row count is the dataset's exact count; the statistics come from a sample of at
most ``sample_rows`` rows, and the profile says when they do. Values of personal-data
columns (``metadata.pii``) never leave this function: their frequent values, extremes
and histogram are dropped before the profile is returned, so nothing stored or shown
from a profile can reveal them.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from ducta_server.understand.reader import DEFAULT_SAMPLE_ROWS, DatasetFiles, Reader, locate

#: The figures of a column that are its values, hidden for personal data.
_VALUE_FIELDS = ("minimum", "maximum", "p01", "p99", "mean", "stddev", "min_text", "max_text")


def measure(
    project_root: Path,
    env: str,
    dataset: str,
    *,
    pii: Iterable[str] = (),
    sample_rows: int = DEFAULT_SAMPLE_ROWS,
    files: Optional[DatasetFiles] = None,
) -> Dict[str, Any]:
    """The profile of *dataset* in *env*, as JSON-ready data."""
    from ducta import profile_dataset

    files = files or locate(project_root, env, dataset)
    with Reader([files]) as reader:
        total = reader.count()
        frame = reader.sample(sample_rows, total=total)
    profile = profile_dataset(frame, dataset_name=dataset).to_dict()
    sampled = total > len(frame)
    profile.update(
        row_count=total,
        sampled=sampled,
        sample_rows=len(frame) if sampled else None,
        format=files.format,
        fingerprint=files.fingerprint(),
        env=env,
        profiled_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    )
    hide(profile, pii)
    return profile


def hide(profile: Dict[str, Any], pii: Iterable[str]) -> None:
    """Drop the values of personal-data columns from *profile*, in place."""
    hidden = {c.lower() for c in pii}
    for column in profile.get("columns", []):
        # Hiding is additive: a column already hidden stays hidden.
        is_pii = bool(column.get("pii")) or str(column.get("name", "")).lower() in hidden
        column["pii"] = is_pii
        if not is_pii:
            continue
        column["top_values"] = {}
        column["histogram"] = []
        for key in _VALUE_FIELDS:
            column[key] = None
