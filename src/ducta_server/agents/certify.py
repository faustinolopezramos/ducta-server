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

The certification gate's action: a person's certification of the run, written and signed
by Ducta (:func:`ducta_server.trust.certification.certify_run`, ADR 0004 C). The platform decides who may certify
(the ``run.certify`` permission); the record and its signature are the engine's.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional


def certify(
    project_root: Path,
    env: str,
    run_id: Optional[str],
    person: Dict[str, Any],
    *,
    checks: Optional[List[Dict[str, Any]]] = None,
    note: str = "",
) -> Dict[str, Any]:
    from ducta_server.agents.runtime import AgentError
    from ducta_server.trust.certification import CertificationError, certify_run

    if not run_id:
        raise AgentError("The validated run has no certificate to certify.", status=409)
    try:
        sealed = certify_run(Path(project_root), env, run_id, person, checks=checks, note=note)
    except CertificationError as e:
        raise AgentError(e.message, status=409) from e
    return {"certification": sealed}
