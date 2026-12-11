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

Credentials for live sources at run time (ADR 0003 §4): when a run's process starts, the
credentials of the project's live sources are read from the store, decrypted in memory
and put in that process's environment as ``<ALIAS>_USER`` / ``<ALIAS>_PASSWORD`` — where
Ducta looks first (``ducta.gate.gateway.credentials.resolve_credentials``). Nothing is
written to disk: no ``.env``, no spec file.

The run's process may start from a worker thread, so this reads the server's database
synchronously (its own small engine on the same URL).
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from loguru import logger

_engine: Any = None
#: Storage credentials as the engines' own libraries read them from the environment
#: (Spark's s3a and ABFS connectors, pyarrow, the cloud SDKs).
STORAGE_ENV = {
    "s3": {"access_key": "AWS_ACCESS_KEY_ID", "secret_key": "AWS_SECRET_ACCESS_KEY",
           "session_token": "AWS_SESSION_TOKEN", "region": "AWS_REGION"},
    "adls": {"account_name": "AZURE_STORAGE_ACCOUNT_NAME", "account_key": "AZURE_STORAGE_ACCOUNT_KEY",
             "sas_token": "AZURE_STORAGE_SAS_TOKEN"},
    "gcs": {"access_token": "GOOGLE_OAUTH_ACCESS_TOKEN"},
    "folder": {},
    # Runs on Databricks authenticate as the connection's token (databricks-connect).
    "databricks": {"host": "DATABRICKS_HOST", "password": "DATABRICKS_TOKEN"},
}  # fmt: skip
_lock = threading.Lock()


def _sync_url(url: str) -> str:
    return (url.replace("sqlite+aiosqlite", "sqlite")
               .replace("postgresql+asyncpg", "postgresql+psycopg")
               .replace("postgresql+psycopg_async", "postgresql+psycopg"))  # fmt: skip


def _sync_engine() -> Any:
    global _engine
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool

    from ducta_server.server.config import get_settings

    url = get_settings().database_url.strip()
    if not url:
        return None
    with _lock:
        if _engine is None or str(_engine.url) != _sync_url(url):
            _engine = create_engine(_sync_url(url), poolclass=NullPool)
        return _engine


def env_for_project(project_id: str, user_id: Optional[str] = None) -> Dict[str, str]:
    """``{<ALIAS>_USER, <ALIAS>_PASSWORD}`` for every live source of *project_id* (the
    person's own credential for a per-user connection)."""
    from sqlalchemy import text

    from ducta_server.connect.secrets import decrypt
    from ducta_server.server.config import get_settings

    engine = _sync_engine()
    if engine is None:
        return {}
    env: Dict[str, str] = {}
    allow_keychain = not get_settings().requires_strong_credentials()
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT s.slug, s.metadata, c.id, c.config, c.credential_mode, c.status, c.kind "
            "FROM sources s JOIN connections c ON c.id = s.connection_id WHERE s.project_id = :p"
        ), {"p": project_id}).fetchall()  # fmt: skip
        for slug, metadata, conn_id, config, mode, status, kind in rows:
            if not (json.loads(metadata or "{}").get("live")) or status != "registered":
                continue
            who = user_id if mode == "per_user" else None
            if mode == "per_user" and who is None:
                continue
            q = ("SELECT ciphertext FROM connection_credentials WHERE connection_id = :c AND status = 'active' AND "
                 + ("user_id IS NULL" if who is None else "user_id = :u"))  # fmt: skip
            secret = conn.execute(text(q), {"c": conn_id, "u": who}).scalar()
            values: Dict[str, Any] = (
                decrypt(secret, allow_keychain=allow_keychain) if secret else {}
            )
            if kind in STORAGE_ENV:
                cfg = json.loads(config or "{}")
                for field, var in STORAGE_ENV[kind].items():
                    value = values.get(field) or cfg.get(field)
                    if value:
                        env[var] = str(value)
                continue
            user = values.get("username") or json.loads(config or "{}").get("username")
            password = values.get("password")
            if user and password:
                env[f"{slug.upper()}_USER"] = str(user)
                env[f"{slug.upper()}_PASSWORD"] = str(password)
    return env


def env_for_root(project_root: Path, user_id: Optional[str] = None) -> Dict[str, str]:
    """:func:`env_for_project` for the project at *project_root* (its folder name is its id);
    empty, with a log line, when the store cannot be read."""
    try:
        return env_for_project(Path(project_root).resolve().name, user_id)
    except Exception as e:  # noqa: BLE001 — a run without live sources must still start
        logger.warning("Live source credentials could not be read: {}", e)
        return {}
