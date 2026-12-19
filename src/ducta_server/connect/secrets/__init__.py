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

Credentials of connections, one responsibility in two modules:

* :mod:`.store` — encrypted at rest (Fernet), key from ``DUCTA_SECRETS_KEY`` or the
  keychain, rotation;
* :mod:`.backends` — a reference (``ref:vault:…``, ``ref:aws:…``, ``ref:azure:…``,
  ``ref:databricks:…``) resolved from an external secret manager when it is used.
"""

from ducta_server.connect.secrets.backends import PREFIX, is_reference, reference, resolve
from ducta_server.connect.secrets.store import (
    KEY_ENV,
    KEYRING_SERVICE,
    KEYRING_USER,
    configured_keys,
    decrypt,
    encrypt,
    rotate,
)

__all__ = [
    "KEY_ENV",
    "KEYRING_SERVICE",
    "KEYRING_USER",
    "PREFIX",
    "configured_keys",
    "decrypt",
    "encrypt",
    "is_reference",
    "reference",
    "resolve",
    "rotate",
]
