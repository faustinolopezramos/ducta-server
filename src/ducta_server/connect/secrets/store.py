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

Database credentials, encrypted at rest (Fernet: AES-128-CBC + HMAC-SHA256).

The key comes from ``DUCTA_SECRETS_KEY`` (required in production and wherever accounts
are on); on a personal machine, without it, one is created once and kept in the system
keychain. Without either, credentials are not stored at all. Only the ciphertext reaches
the database; the API says whether credentials are set, never what they are.

Rotation: ``DUCTA_SECRETS_KEY`` may hold several keys separated by commas, the new one
first (``new,old``). New credentials are encrypted with the first; any of them reads
what is stored. ``ducta-server server rotate-secrets`` then encrypts everything stored again
with the first key, after which the old one can be removed.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from ducta_server.connect.errors import SecretsUnavailable

KEY_ENV = "DUCTA_SECRETS_KEY"
KEYRING_SERVICE = "ducta-ai-connect"
KEYRING_USER = "credentials-key"


def _fernet(keys: List[bytes]) -> Any:
    """One cipher over *keys*: it encrypts with the first and decrypts with any."""
    from cryptography.fernet import Fernet, MultiFernet

    try:
        return MultiFernet([Fernet(key) for key in keys])
    except (ValueError, TypeError) as e:
        raise SecretsUnavailable(
            f"{KEY_ENV} is not a valid key (or comma-separated list of keys): create one with "
            'python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
        ) from e


def _keychain_key(create: bool) -> Optional[bytes]:
    from ducta_server.ai.secrets import keychain_available

    if not keychain_available():
        return None
    import keyring

    stored = keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
    if stored:
        return stored.encode()
    if not create:
        return None
    from cryptography.fernet import Fernet

    key = Fernet.generate_key()
    keyring.set_password(KEYRING_SERVICE, KEYRING_USER, key.decode())
    return key


def configured_keys() -> List[bytes]:
    """The keys in ``DUCTA_SECRETS_KEY``, the one that encrypts first (empty if unset)."""
    return [k.strip().encode() for k in os.environ.get(KEY_ENV, "").split(",") if k.strip()]


def _key(create: bool, allow_keychain: bool) -> List[bytes]:
    configured = configured_keys()
    if configured:
        return configured
    if allow_keychain:
        key = _keychain_key(create)
        if key:
            return [key]
    raise SecretsUnavailable(
        f"Credentials cannot be stored safely: set {KEY_ENV} on the server"
        + ("" if allow_keychain else " (required here: no keychain is used for a shared server)")
        + "."
    )


def encrypt(values: Dict[str, Any], *, allow_keychain: bool = True) -> str:
    token: bytes = _fernet(_key(True, allow_keychain)).encrypt(json.dumps(values).encode())
    return token.decode()


def rotate(token: str, *, allow_keychain: bool = True) -> str:
    """Encrypt *token* again with the first key (a reference holds no secret: kept as is)."""
    from ducta_server.connect.secrets.backends import is_reference

    if is_reference(token):
        return token
    return _rotate(token, allow_keychain=allow_keychain)


def _rotate(token: str, *, allow_keychain: bool = True) -> str:
    """*token* encrypted again with the first key; raises :class:`SecretsUnavailable` if
    no key reads it."""
    from cryptography.fernet import InvalidToken

    try:
        rotated: bytes = _fernet(_key(False, allow_keychain)).rotate(token.encode())
    except InvalidToken as e:
        raise SecretsUnavailable(f"No key in {KEY_ENV} reads these credentials.") from e
    return rotated.decode()


def decrypt(token: str, *, allow_keychain: bool = True) -> Dict[str, Any]:
    """A stored credential's values: decrypted, or — for a reference (``ref:vault:…``) —
    read now from its secret backend (:mod:`ducta_server.connect.secrets.backends`)."""
    from cryptography.fernet import InvalidToken

    from ducta_server.connect.secrets.backends import is_reference, resolve

    if is_reference(token):
        return resolve(token)
    try:
        data = _fernet(_key(False, allow_keychain)).decrypt(token.encode())
    except InvalidToken as e:
        raise SecretsUnavailable(
            f"The stored credentials cannot be read with this key ({KEY_ENV} changed?): "
            "enter them again."
        ) from e
    value = json.loads(data.decode())
    return value if isinstance(value, dict) else {}
