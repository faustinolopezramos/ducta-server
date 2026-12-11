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

ducta_server — Asistente de inteligencia empresarial.

* :mod:`ducta_server.ai` — everything done with a model (moved from ``ducta.ai``).
* :mod:`ducta_server.server` — the REST API, WebSockets and web app (moved from the
  ``ducta-server`` 0.3 distribution, which this package continues).

Ducta (``import ducta``) is the pipeline engine underneath (ADR 0001).
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("ducta-server")
except PackageNotFoundError:  # pragma: no cover - running from a source tree
    __version__ = "0.0.0+unknown"
