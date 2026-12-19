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

How fresh a dataset is, from the run certificates: the newest run that wrote it, and the
newest one that a person certified. What analysis may
read is the certified version; a newer, uncertified or failed run is reported, never
silently used.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional


def _output(certificate: Dict[str, Any], dataset: str) -> Optional[Dict[str, Any]]:
    """What the run recorded of *dataset* (its fingerprint), or None if it did not write
    it. The name must match exactly: ``sales`` is not ``gold.my_sales``."""
    outputs = certificate.get("outputs") or {}
    for key, value in outputs.items():
        named = value if isinstance(value, dict) else {}
        if dataset in (key, named.get("dataset"), named.get("name")):
            return named
    return None


def _wrote(certificate: Dict[str, Any], dataset: str) -> bool:
    return _output(certificate, dataset) is not None


def _current_matches(project_root: Path, written: Dict[str, Any]) -> Optional[bool]:
    """Whether the files now at the dataset's path are the ones the run wrote (by their
    size on disk, which the run recorded); None when that cannot be told (not a local path,
    or no size recorded)."""
    filepath, size = written.get("filepath"), written.get("file_size_bytes")
    if not filepath or size is None or "://" in str(filepath):
        return None
    path = Path(filepath)
    path = path if path.is_absolute() else Path(project_root) / path
    if not path.exists():
        return False
    try:
        # As Ducta records it: one file's size, or the sum of a folder's files.
        now = (
            path.stat().st_size
            if path.is_file()
            else sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
        )
    except OSError:
        return None
    return bool(now == size)


def dataset_freshness(project_root: Path, env: Optional[str], dataset: str) -> Dict[str, Any]:
    """``{"latest": {...} | None, "certified": {...} | None, "stale_hours": float | None}``:
    the newest run that wrote *dataset* (any status) and the newest certified one (its
    certification verifies), each as ``{"run_id", "status", "ended_at"}``; ``stale_hours`` is
    how old the certified version is."""
    from ducta import (
        iter_certificate_dirs,
        load_certificate,
        resolve_signing_key_from_dir,
        verify_certificate,
    )

    from ducta_server.trust.certificates import candidate_runs_dirs
    from ducta_server.trust.certification import load_certification, verify_certification

    found = []
    for _env, runs_dir in candidate_runs_dirs(Path(project_root), env):
        for run_id, run_dir in iter_certificate_dirs(runs_dir):
            try:
                cert = load_certificate(run_dir / "certificate.json")
            except Exception:  # noqa: BLE001 — a corrupt certificate is skipped
                continue
            if _wrote(cert, dataset):
                found.append(
                    (
                        str(cert.get("ended_at") or cert.get("started_at") or ""),
                        run_id,
                        run_dir,
                        cert,
                    )
                )
    found.sort(key=lambda f: f[0], reverse=True)

    def summary(entry: Any) -> Dict[str, Any]:
        ended, run_id, _dir, cert = entry
        return {
            "run_id": cert.get("run_id", run_id),
            "status": cert.get("status"),
            "ended_at": ended,
        }

    latest = summary(found[0]) if found else None
    certified = None
    current = None
    # With a signing key, only what it signed counts: an unsigned certificate and
    # certification are files anyone who can write the runs folder can make.
    key = resolve_signing_key_from_dir(Path(project_root))
    for entry in found:
        if (
            entry[3].get("status") == "success"
            and load_certification(entry[2])
            and verify_certification(entry[2], key, require_signature=True)["ok"]
            and verify_certificate(entry[2] / "certificate.json", key).ok
            and (key is None or entry[3].get("signature"))
        ):
            current = _current_matches(project_root, _output(entry[3], dataset) or {})
            certified = {
                **summary(entry),
                "certified_by": (load_certification(entry[2]) or {}).get("certified_by"),
            }
            break
    stale = None
    if certified and certified["ended_at"]:
        try:
            ended = datetime.fromisoformat(certified["ended_at"].replace("Z", "+00:00"))
            stale = round((datetime.now(timezone.utc) - ended).total_seconds() / 3600, 2)
        except ValueError:
            stale = None
    newer = bool(latest and certified and latest["run_id"] != certified["run_id"])
    return {"dataset": dataset, "latest": latest, "certified": certified, "stale_hours": stale,
            "newer_uncertified": newer,
            # The data analysis reads is the files there now: they must be the certified
            # run's. Unknown (a remote path) counts as changed when a newer run wrote it.
            "current_is_certified": bool(certified) and (current if current is not None else not newer)}  # fmt: skip
