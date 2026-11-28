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

The model half of Ducta's intents (ADR-0002).

* :mod:`~ducta_ai.ai.intent.compile` — asks the model for the one function an
  intent needs, sends back what failed, returns a draft;
* :mod:`~ducta_ai.ai.intent.draft` — drafts an intent from a description;
* :mod:`~ducta_ai.ai.intent.owned` — refuses AI edits of a pipeline an intent owns.

The format, the files Ducta writes, the proof, the lock and the run guard need
no model and live in :mod:`ducta.intent`.
"""
