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

``/api/projects``: projects (list, create, import, update, delete), their pipelines and
datasets, validating unsaved edits, staleness, effective configuration per environment,
previews, metrics, governance, the code index, edits as operations, comparing
environments, and starting runs and sweeps. Alerts, comments, plans, quality, templates
and tests are sub-routers of their own (``project_*.py``) included here.
"""

from __future__ import annotations

from fastapi import APIRouter

from ducta_server.server.routes.projects.crud import router as _crud_router
from ducta_server.server.routes.projects.insights import router as _insights_router
from ducta_server.server.routes.projects.pipelines import router as _pipelines_router
from ducta_server.server.routes.projects.runs import router as _runs_router
from ducta_server.server.routes.projects.schemas import router as _schemas_router
from ducta_server.server.routes.projects.tools import router as _tools_router

router = APIRouter()
# In the order the routes were declared: FastAPI matches them in this order.
router.include_router(_crud_router)
router.include_router(_pipelines_router)
router.include_router(_insights_router)
router.include_router(_tools_router)
router.include_router(_runs_router)
router.include_router(_schemas_router)

# ── Sub-routers: the same /projects prefix and tag, kept in their own modules ──
from ducta_server.server.routes import (  # noqa: E402 — they import nothing from this package
    project_alerts,
    project_comments,
    project_plans,
    project_quality,
    project_templates,
    project_tests,
)

for _module in (
    project_templates,
    project_tests,
    project_quality,
    project_comments,
    project_alerts,
    project_plans,
):
    # They declare no prefix: they are served under this package's /projects.
    router.include_router(_module.router, prefix="/projects", tags=["Projects"])

# The dependencies other routers use, and the keys tests override (`_project_deps`).
from ducta_server.server.routes._project_deps import (  # noqa: E402
    DatasetServiceDep,
    ProjectServiceDep,
    _dataset_svc,
    _project_svc,
)

__all__ = ["DatasetServiceDep", "ProjectServiceDep", "_dataset_svc", "_project_svc", "router"]
