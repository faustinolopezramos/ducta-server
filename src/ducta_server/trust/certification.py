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

A person's certification of a run (ducta-server's ADR 0004, part C): who certified it, when,
against which checks, bound to the run certificate's hash and signed like it (HMAC or
Ed25519, :mod:`ducta.core.signing`).

It is a document of its own, ``certification.json`` next to ``certificate.json``: the
certificate stays exactly as the run sealed it, and the certification cannot be moved to
another run (it names the certificate's hash). It is written once; certifying a run
again is refused.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

FILE = "certification.json"


class CertificationError(ValueError):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _canonical(data: Dict[str, Any]) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def _hash(content: Dict[str, Any]) -> str:
    return "sha256:" + hashlib.sha256(_canonical(content).encode("utf-8")).hexdigest()


def find_run_dir(project_root: Path, env: Optional[str], run_id: str) -> Path:
    from ducta.core.certificate import find_certificate_dir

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
    from ducta.core.certificate import (
        load_certificate,
        resolve_signing_key_from_dir,
        verify_certificate,
    )
    from ducta.core.signing import ed25519_sign, is_pem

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
    sealed = {**content, "certification_hash": _hash(content)}
    key = key if key is not None else resolve_signing_key_from_dir(Path(project_root))
    if key:
        if is_pem(key):
            sealed["signature"], sealed["key_id"] = ed25519_sign(key, sealed["certification_hash"])
        else:
            digest = hmac.new(
                key, sealed["certification_hash"].encode("utf-8"), hashlib.sha256
            ).hexdigest()
            sealed["signature"] = "hmac-sha256:" + digest
            sealed["key_id"] = hashlib.sha256(key).hexdigest()[:8]
    with open(target, "x", encoding="utf-8") as f:  # write once: never over another
        json.dump(sealed, f, indent=2, sort_keys=True)
    return sealed


def load_certification(run_dir: Path) -> Optional[Dict[str, Any]]:
    path = Path(run_dir) / FILE
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def verify_certification(run_dir: Path, key: Optional[bytes] = None) -> Dict[str, Any]:
    """``{"ok", "reason"}``: the certification is unaltered, names this run's
    certificate, and (with *key*) carries a valid signature."""
    from ducta.core.certificate import load_certificate
    from ducta.core.signing import ED25519_PREFIX, ed25519_verify, is_pem

    data = load_certification(run_dir)
    if data is None:
        return {"ok": False, "reason": "the run is not certified"}
    content = {
        k: v for k, v in data.items() if k not in ("certification_hash", "signature", "key_id")
    }
    if _hash(content) != data.get("certification_hash"):
        return {"ok": False, "reason": "the certification was altered"}
    certificate = load_certificate(Path(run_dir) / "certificate.json")
    if certificate.get("certificate_hash") != data.get("certificate_hash"):
        return {"ok": False, "reason": "the certification names another certificate"}
    signature = data.get("signature")
    if key is None or not signature:
        return {
            "ok": True,
            "reason": "integrity OK" + (" (signature not checked)" if signature else " (unsigned)"),
        }
    if str(signature).startswith(ED25519_PREFIX):
        valid = is_pem(key) and ed25519_verify(key, data["certification_hash"], str(signature))
    else:
        expected = (
            "hmac-sha256:"
            + hmac.new(key, data["certification_hash"].encode("utf-8"), hashlib.sha256).hexdigest()
        )
        valid = hmac.compare_digest(expected, str(signature))
    return {"ok": valid, "reason": "signature valid" if valid else "signature does not match"}
