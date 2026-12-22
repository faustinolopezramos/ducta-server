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

AI pipeline builder over HTTP — what ``ducta-server`` does, for the UI.

* ``/ai/settings``, ``/ai/key``, ``/ai/models`` — the server's model, chosen
  and keyed from the UI. Changing them needs ``ai.configure`` (admins): it is
  the server's choice, and a remote provider receives project configuration.
* ``/projects/{id}/ai/jobs`` — a draft takes minutes with a local model, so it
  runs as a job the client polls; each validation attempt shows up as it ends.
* ``/projects/{id}/ai/drafts`` — the saved drafts; applying one needs
  ``pipeline.write`` and writes files without committing them.
* ``/ai/evals`` — ``ducta-server eval`` for the server's model: a job on Ducta's
  template project, and the reports kept in ``~/.ducta/ai/evals`` (the CLI's
  too). Admins only (``ai.configure``): it spends the server's key.

An API key goes in and never comes out: responses carry its source and a mask.
"""

from __future__ import annotations

from fastapi import APIRouter

from ducta_server.server.routes.ai.drafts import router as _drafts_router
from ducta_server.server.routes.ai.evals import router as _evals_router
from ducta_server.server.routes.ai.jobs import router as _jobs_router
from ducta_server.server.routes.ai.reviews import router as _reviews_router
from ducta_server.server.routes.ai.settings import router as _settings_router

router = APIRouter()
# In the order the routes were declared: FastAPI matches them in this order.
router.include_router(_settings_router)
router.include_router(_reviews_router)
router.include_router(_jobs_router)
router.include_router(_evals_router)
router.include_router(_drafts_router)

# What other routers and the tests reach by this package's name.
from ducta_server.server.routes.ai.evals import _summary  # noqa: E402
from ducta_server.server.routes.ai.jobs import (  # noqa: E402
    _JOB_ID,
    JOB_KINDS,
    _format_run_errors,
    _jobs,
)
from ducta_server.server.routes.ai.models import _MAX_RUNNING, JobRequest  # noqa: E402

__all__ = [
    "JOB_KINDS",
    "_JOB_ID",
    "_MAX_RUNNING",
    "JobRequest",
    "_format_run_errors",
    "_jobs",
    "_summary",
    "router",
]
