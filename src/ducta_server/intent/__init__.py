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

Intents: a dataset said as an intent, compiled once, and proved without a model.

An intent (``intents/<name>.intent.yaml``) says what one dataset must be.

* :mod:`~ducta_server.intent.spec` — the format;
* :mod:`~ducta_server.intent.render` — the files written for it;
* :mod:`~ducta_server.intent.verify` — the proof (examples, types, rules);
* :mod:`~ducta_server.intent.lock` — the lock and the intent's state;
* :mod:`~ducta_server.intent.guard` — the check before a run this platform launches;
* :mod:`~ducta_server.intent.commands` — ``ducta-server intent`` and ``compile --stub|--verify``;
* :mod:`~ducta_server.intent.compile`, :mod:`~ducta_server.intent.draft` — the halves that ask a
  model; :mod:`~ducta_server.intent.owned` refuses AI edits of a pipeline an intent owns.
"""
