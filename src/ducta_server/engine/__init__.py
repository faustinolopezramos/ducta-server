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

The engine adapter: the one place ducta_server reaches into Ducta's internal modules. The
rest of ducta_server imports Ducta through here, through Ducta's top-level API, or through
the utilities in :data:`UTILITIES` (``tests/test_ducta_boundary.py`` holds it).

One module per moment of a project's life:

* :mod:`ducta_server.engine.edit` — write and read the project's files and settings;
* :mod:`ducta_server.engine.compile` — intents to pipelines, changes checked before saving;
* :mod:`ducta_server.engine.run` — run a project, see it run;
* :mod:`ducta_server.engine.audit` — certificates, previews, freshness, streams, models.

Every name is re-exported lazily, so importing a moment loads nothing.
"""

from __future__ import annotations

from typing import Tuple

MOMENTS: Tuple[str, ...] = ("edit", "compile", "run", "audit")
#: Ducta's low-level helpers, imported where they are.
UTILITIES: Tuple[str, ...] = ("ducta.fsio", "ducta.locking", "ducta.redaction")
