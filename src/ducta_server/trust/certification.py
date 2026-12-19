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

A person's certification of a run (part C): who certified it, when,
against which checks, bound to the run certificate's hash and signed like it (HMAC or
Ed25519, by Ducta: ``ducta.canonical_hash``, ``ducta.sign_digest``, ``ducta.verify_digest``,
``ducta.resolve_signing_key_from_dir``).

It is a document of its own, ``certification.json`` next to ``certificate.json``: the
certificate stays exactly as the run sealed it, and the certification cannot be moved to
another run (it names the certificate's hash). It is written once; certifying a run
again is refused.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

FILE = "certification.json"


class CertificationError(ValueError):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def find_run_dir(project_root: Path, env: Optional[str], run_id: str) -> Path:
    from ducta import find_certificate_dir

    from ducta_server.trust.certificates import candidate_runs_dirs

    for _env, runs_dir in candidate_runs_dirs(Path(project_root), env):
        found = find_certificate_dir(runs_dir, run_id)
        if found is not None:
            return Path(found)
    raise CertificationError(f"No run certificate '{run_id}' in this project.")


def certify_run(
    project_root: Path,
    env: Optional[str],
    run_id: str,
    certified_by: Dict[str, Any],
    *,
    checks: Optional[List[Dict[str, Any]]] = None,
    note: str = "",
    key: Optional[bytes] = None,
) -> Dict[str, Any]:
    """Certify the run *run_id* for the person *certified_by* (``{"id", "username"}``).

    Refused when the run did not succeed, its certificate does not verify, or it is
    certified already. Signed with *key* (or the project's signing key) when there is one.
    """
    from ducta import (
        canonical_hash,
        load_certificate,
        resolve_signing_key_from_dir,
        sign_digest,
        verify_certificate,
    )

    run_dir = find_run_dir(project_root, env, run_id)
    target = run_dir / FILE
    if target.exists():
        raise CertificationError(f"Run {run_id} is certified already.")
    certificate = load_certificate(run_dir / "certificate.json")
    if certificate.get("status") != "success":
        raise CertificationError(
            f"Run {run_id} did not succeed ({certificate.get('status')}): it cannot be certified."
        )
    if not verify_certificate(run_dir / "certificate.json").ok:
        raise CertificationError(
            f"Run {run_id}'s certificate does not verify: it cannot be certified."
        )
    content = {
        "run_id": certificate.get("run_id", run_id),
        "certificate_hash": certificate.get("certificate_hash"),
        "certified_by": {k: certified_by.get(k) for k in ("id", "username") if certified_by.get(k)},
        "certified_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "checks": list(checks or []),
        "note": note,
    }
    sealed = {**content, "certification_hash": canonical_hash(content)}
    key = key if key is not None else resolve_signing_key_from_dir(Path(project_root))
    if key:
        sealed["signature"], sealed["key_id"] = sign_digest(key, sealed["certification_hash"])
    with open(target, "x", encoding="utf-8") as f:  # write once: never over another
        json.dump(sealed, f, indent=2, sort_keys=True)
    return sealed


def load_certification(run_dir: Path) -> Optional[Dict[str, Any]]:
    path = Path(run_dir) / FILE
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def verify_certification(
    run_dir: Path, key: Optional[bytes] = None, *, require_signature: bool = False
) -> Dict[str, Any]:
    """``{"ok", "reason"}``: the certification is unaltered, names this run's
    certificate, and (with *key*) carries a valid signature. With *require_signature*
    and a *key*, an unsigned certification is refused: anyone who can write the run
    folder can write a matching unsigned one."""
    from ducta import canonical_hash, load_certificate, verify_digest

    data = load_certification(run_dir)
    if data is None:
        return {"ok": False, "reason": "the run is not certified"}
    content = {
        k: v for k, v in data.items() if k not in ("certification_hash", "signature", "key_id")
    }
    if canonical_hash(content) != data.get("certification_hash"):
        return {"ok": False, "reason": "the certification was altered"}
    certificate = load_certificate(Path(run_dir) / "certificate.json")
    if certificate.get("certificate_hash") != data.get("certificate_hash"):
        return {"ok": False, "reason": "the certification names another certificate"}
    signature = data.get("signature")
    if key is not None and require_signature and not signature:
        return {"ok": False, "reason": "the certification is not signed, but this project signs"}
    if key is None or not signature:
        return {
            "ok": True,
            "reason": "integrity OK" + (" (signature not checked)" if signature else " (unsigned)"),
        }
    # None: a key of the other kind (an Ed25519 signature checked with an HMAC secret).
    valid = bool(verify_digest(key, data["certification_hash"], str(signature)))
    return {"ok": valid, "reason": "signature valid" if valid else "signature does not match"}
