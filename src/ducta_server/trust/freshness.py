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

How fresh a dataset is, from the run certificates: the newest run that wrote it, and the
newest one that a person certified (ducta-server's ADR 0004 C / 0008). What analysis may
read is the certified version; a newer, uncertified or failed run is reported, never
silently used.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional


def _wrote(certificate: Dict[str, Any], dataset: str) -> bool:
    outputs = certificate.get("outputs") or {}
    if dataset in outputs:
        return True
    for key, value in outputs.items():
        if isinstance(value, dict) and dataset in (value.get("dataset"), value.get("name")):
            return True
        if str(key).endswith(dataset):
            return True
    return False


def dataset_freshness(project_root: Path, env: Optional[str], dataset: str) -> Dict[str, Any]:
    """``{"latest": {...} | None, "certified": {...} | None, "stale_hours": float | None}``:
    the newest run that wrote *dataset* (any status) and the newest certified one (its
    certification verifies), each as ``{"run_id", "status", "ended_at"}``; ``stale_hours`` is
    how old the certified version is."""
    from ducta.core.certificate import iter_certificate_dirs, load_certificate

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
    for entry in found:
        if (
            entry[3].get("status") == "success"
            and load_certification(entry[2])
            and verify_certification(entry[2])["ok"]
        ):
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
    return {"dataset": dataset, "latest": latest, "certified": certified, "stale_hours": stale,
            "newer_uncertified": bool(latest and certified and latest["run_id"] != certified["run_id"])}  # fmt: skip
