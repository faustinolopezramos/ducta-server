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

Credentials kept outside DUCTA: a connection's credential may be a
*reference* — ``ref:<backend>:<locator>`` — instead of a value encrypted here. It is read
from the backend each time it is needed and never stored in DUCTA's database.

| Backend | Locator | Needs |
|---|---|---|
| ``vault`` | ``<mount>/data/<path>`` (KV v2) | ``VAULT_ADDR``, ``VAULT_TOKEN`` (httpx) |
| ``aws`` | the secret's name or ARN (a JSON secret) | ``boto3`` and the AWS credential chain |
| ``azure`` | ``<vault-name>/<secret-name>`` (a JSON secret) | ``azure-keyvault-secrets``, ``azure-identity`` |
| ``databricks`` | ``<scope>/<key>`` (a JSON secret) | ``databricks-sdk`` and its configuration |

The server reads a reference with its own identity, so who may point at what is limited:
``DUCTA_SECRET_REFERENCES`` lists the allowed prefixes (``vault:secret/data/ducta/,
aws:ducta/``); with it unset only an administrator (``connection.manage``) may add one.

A secret's value is a JSON object (``{"username": ..., "password": ...}``); a plain text
value is taken as the password.
"""

from __future__ import annotations

import base64
import json
import os
from typing import Any, Callable, Dict

from ducta_server.connect.errors import ConnectError, SecretsUnavailable

PREFIX = "ref:"


def is_reference(stored: str) -> bool:
    return isinstance(stored, str) and stored.startswith(PREFIX)


def allowed(backend: str, locator: str, may_manage: bool) -> None:
    """Refuse a reference this person may not make: one outside ``DUCTA_SECRET_REFERENCES``
    (when set; ``*`` allows any), or any at all without ``connection.manage`` when unset.
    The server's identity can read far more than one connection's secret."""
    prefixes = [
        p.strip() for p in os.environ.get("DUCTA_SECRET_REFERENCES", "").split(",") if p.strip()
    ]
    parts = locator.replace("\\", "/").split("/")
    if ".." in parts or "." in parts:
        raise ConnectError("A secret's location cannot contain '.' or '..'.", status=422)
    if not prefixes:
        if may_manage:
            return
        raise ConnectError(
            "Only an administrator can point a credential at a secret store, unless "
            "DUCTA_SECRET_REFERENCES names the locations others may use.",
            status=403,
        )
    full = f"{backend}:{locator}"
    if "*" in prefixes or any(full.startswith(p) for p in prefixes):
        return
    raise ConnectError(
        f"'{full}' is outside the secret locations this server allows (DUCTA_SECRET_REFERENCES).",
        status=403,
    )


def reference(backend: str, locator: str) -> str:
    if backend not in BACKENDS:
        raise SecretsUnavailable(
            f"Unknown secret backend '{backend}': choose {', '.join(BACKENDS)}."
        )
    if not locator or "\n" in locator:
        raise SecretsUnavailable("Give the secret's location in the backend.")
    return f"{PREFIX}{backend}:{locator}"


def _values(text: str) -> Dict[str, Any]:
    try:
        value = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return {"password": text}
    return value if isinstance(value, dict) else {"password": str(value)}


def _vault(locator: str) -> Dict[str, Any]:
    import httpx

    addr, token = os.environ.get("VAULT_ADDR", "").rstrip("/"), os.environ.get("VAULT_TOKEN")
    if not addr or not token:
        raise SecretsUnavailable("Vault needs VAULT_ADDR and VAULT_TOKEN on the server.")
    response = httpx.get(
        f"{addr}/v1/{locator.lstrip('/')}", headers={"X-Vault-Token": token}, timeout=10
    )
    if response.status_code != 200:
        raise SecretsUnavailable(f"Vault refused the secret ({response.status_code}).")
    data = response.json().get("data") or {}
    return dict(data.get("data") or data)


def _aws(locator: str) -> Dict[str, Any]:
    try:
        import boto3  # type: ignore[import-not-found]
    except ImportError as e:
        raise SecretsUnavailable(
            'AWS Secrets Manager needs boto3: pip install "ducta-server[aws]".'
        ) from e
    value = boto3.client("secretsmanager").get_secret_value(SecretId=locator)
    return _values(value.get("SecretString") or base64.b64decode(value["SecretBinary"]).decode())


def _azure(locator: str) -> Dict[str, Any]:
    try:
        from azure.identity import DefaultAzureCredential  # type: ignore[import-not-found]
        from azure.keyvault.secrets import SecretClient  # type: ignore[import-not-found]
    except ImportError as e:
        raise SecretsUnavailable(
            'Azure Key Vault needs azure-keyvault-secrets: pip install "ducta-server[azure]".'
        ) from e
    vault, _, name = locator.partition("/")
    client = SecretClient(
        vault_url=f"https://{vault}.vault.azure.net", credential=DefaultAzureCredential()
    )
    return _values(client.get_secret(name).value or "")


def _databricks(locator: str) -> Dict[str, Any]:
    try:
        from databricks.sdk import WorkspaceClient  # type: ignore[import-not-found]
    except ImportError as e:
        raise SecretsUnavailable(
            'Databricks secret scopes need databricks-sdk: pip install "ducta-server[databricks]".'
        ) from e
    scope, _, key = locator.partition("/")
    value = WorkspaceClient().secrets.get_secret(scope=scope, key=key).value or ""
    return _values(base64.b64decode(value).decode())


BACKENDS: Dict[str, Callable[[str], Dict[str, Any]]] = {
    "vault": _vault, "aws": _aws, "azure": _azure, "databricks": _databricks,
}  # fmt: skip


def resolve(stored: str) -> Dict[str, Any]:
    """The credential a reference points at, read now from its backend."""
    backend, _, locator = stored[len(PREFIX) :].partition(":")
    if backend not in BACKENDS:
        raise SecretsUnavailable(f"Unknown secret backend '{backend}'.")
    try:
        return BACKENDS[backend](locator)
    except SecretsUnavailable:
        raise
    except Exception as e:  # noqa: BLE001 — the backend's own error, without the secret
        raise SecretsUnavailable(
            f"The {backend} secret could not be read: {type(e).__name__}"
        ) from e
