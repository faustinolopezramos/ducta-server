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

Moving a project's engine connections out of its plain-text ``.env`` (ADR 0003 §4): each
source of the project's sources file that keeps a login in ``.env`` becomes its owner's
personal connection (credential encrypted, version 1) and a live binding in the project,
under the same name — so ingest nodes keep working, now with credentials the server
injects per run — and its lines leave ``.env``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from ducta_server.connect.secrets import encrypt


async def import_env_credentials(
    project_id: str, project_root: Path, owner: Any, *, allow_keychain: bool
) -> List[Dict[str, Any]]:
    from ducta_server.engine.edit import IngestionService
    from ducta_server.server.db.stores.connection_store import ConnectionStore
    from ducta_server.server.db.stores.source_store import SourceStore

    service = IngestionService(Path(project_root))
    connections, sources = ConnectionStore(), SourceStore()
    taken = set(await sources.slugs(project_id))
    moved: List[Dict[str, Any]] = []
    for entry in service.list_connections():
        name = str(entry.get("name"))
        login = service.credentials_from_dotenv(name)
        if login is None:
            continue
        if name in taken:
            moved.append({"name": name, "moved": False, "reason": "a source of that name exists"})
            continue
        cfg = service.get_connection(name)
        config = {k: cfg.get(k) for k in ("host", "port", "database") if cfg.get(k) is not None}
        config["username"] = login["username"]
        conn = await connections.create(name=name, kind=str(cfg.get("type") or cfg.get("source_type")),
                                        scope="personal", owner=owner, config=config,
                                        last_test={"imported_from": ".env"})  # fmt: skip
        await connections.add_credential(
            conn["id"],
            encrypt(
                {"username": login["username"], "password": login["password"]},
                allow_keychain=allow_keychain,
            ),
        )
        await sources.create(project_id, name=name, slug=name, kind=conn["kind"], description=cfg.get("description"),
                             owner_id=getattr(owner, "id", None), owner_name=getattr(owner, "username", None),
                             status="connected", config=config, connection_id=conn["id"],
                             details={"live": ["*"]})  # fmt: skip
        service.forget_dotenv_credentials(name)
        moved.append({"name": name, "moved": True, "connection_id": conn["id"]})
    return moved
