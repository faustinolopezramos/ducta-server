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

CONNECT: a project's data sources — upload a file or connect a database, preview it,
import it as a dataset of the project (``ducta_server.connect``).

Reading needs ``source.read``; anything that changes a source, or touches credentials,
needs ``source.write``. Uploads stream to the project's quarantine
(``.ducta/uploads/<id>/``) with a size limit enforced while the bytes arrive; they
expire after a day. Imports run after the response; the source's ``status`` follows them.
"""

from __future__ import annotations

from fastapi import APIRouter

from ducta_server.server.routes.sources.databases import router as _databases_router
from ducta_server.server.routes.sources.files import router as _files_router
from ducta_server.server.routes.sources.live import router as _live_router
from ducta_server.server.routes.sources.manage import router as _manage_router

router = APIRouter()
# In the order the routes were declared: FastAPI matches them in this order.
router.include_router(_files_router)
router.include_router(_databases_router)
router.include_router(_live_router)
router.include_router(_manage_router)

# Reached by the tests under this package's name.
from ducta_server.server.routes.sources.common import _IMPORTING, _purge_old_uploads  # noqa: E402

__all__ = ["_IMPORTING", "_purge_old_uploads", "router"]
