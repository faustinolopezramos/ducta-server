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

ducta_server: the platform for Ducta projects. Ducta (``import ducta``), the engine, defines,
runs and checks pipelines; this package adds the web app and its server, people and
roles, stored credentials and AI, and reaches Ducta only through its public API.

* :mod:`ducta_server.server`: the REST and WebSocket API, runs, and the web app.
* :mod:`ducta_server.cli`: the ``ducta-server`` command.
* :mod:`ducta_server.engine`: the adapter to Ducta, by moment (edit, compile, run, audit).
* :mod:`ducta_server.projects`: the validated project store.
* :mod:`ducta_server.ai`, :mod:`ducta_server.intent`, :mod:`ducta_server.agents`:
  everything done with a model, intents, and the guided journey's agents.
* :mod:`ducta_server.connect`, :mod:`ducta_server.understand`, :mod:`ducta_server.analyst`:
  bringing data in, understanding it, and asking about it.
* :mod:`ducta_server.trust`, :mod:`ducta_server.runs`, :mod:`ducta_server.data`,
  :mod:`ducta_server.design`: certificates and certification, reading runs and data.
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("ducta-server")
except PackageNotFoundError:  # pragma: no cover - running from a source tree
    __version__ = "0.0.0+unknown"
