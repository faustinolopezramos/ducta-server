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

Connections, managed apart from projects: personal (their owner's) or
the organization's (``connection.manage``), with versioned credentials tested before they
are activated, grants (``browse`` / ``use`` / ``manage``) and a life cycle
(registered → suspended → retired). A project uses one through a binding
(``POST /projects/{id}/sources/bind``).
"""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path
from typing import Any, Dict, Iterator, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ducta_server.connect import connectors
from ducta_server.connect.errors import CONNECT_ERRORS, ConnectError, message_of, status_of
from ducta_server.connect.secrets import decrypt, encrypt
from ducta_server.server.config import get_settings
from ducta_server.server.db.stores.connection_store import ConnectionStore
from ducta_server.server.dependencies import CurrentUserDep, SourcePathDep, require_permission

router = APIRouter(prefix="/connections", tags=["Connections"])
READ = [Depends(require_permission("source.read"))]
WRITE = [Depends(require_permission("connection.create"))]
_store = ConnectionStore()


@contextlib.contextmanager
def _http() -> Iterator[None]:
    try:
        yield
    except CONNECT_ERRORS as e:
        raise HTTPException(status_code=status_of(e), detail=message_of(e)) from e


def _keychain() -> bool:
    return not get_settings().requires_strong_credentials()


class ConnectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: str = Field(min_length=1, max_length=40)
    config: Dict[str, Any] = Field(default_factory=dict)
    credentials: Dict[str, str] = Field(default_factory=dict)
    scope: Literal["personal", "organization"] = "personal"
    credential_mode: Literal["shared", "per_user"] = "shared"


class TestIn(BaseModel):
    kind: str = Field(min_length=1, max_length=40)
    config: Dict[str, Any] = Field(default_factory=dict)
    credentials: Dict[str, str] = Field(default_factory=dict)


class PatchIn(BaseModel):
    name: Optional[str] = Field(default=None, max_length=120)
    config: Optional[Dict[str, Any]] = None
    scope: Optional[Literal["personal", "organization"]] = None


class CredentialsIn(BaseModel):
    credentials: Dict[str, str] = Field(default_factory=dict)
    #: Or a secret kept in an external manager: ``vault:secret/data/erp``,
    #: ``aws:<name>``, ``azure:<vault>/<name>``, ``databricks:<scope>/<key>``.
    reference: Optional[str] = Field(default=None, max_length=512)
    #: For a per-user connection: this person's own credential.
    mine: bool = False


class GrantIn(BaseModel):
    permission: Literal["browse", "use", "manage"]


async def _test(
    kind: str, config: Dict[str, Any], credentials: Dict[str, str], root: Path
) -> Dict[str, Any]:
    def run() -> Dict[str, Any]:
        connector = connectors.open_connector(kind, {**config, **credentials}, root)
        try:
            return dict(connector.test())
        finally:
            connector.close()

    return await asyncio.to_thread(run)


def _public(kind: str, config: Dict[str, Any]) -> Dict[str, Any]:
    secret_fields = set(connectors.get(kind).secret_fields)
    return {k: v for k, v in config.items() if k not in secret_fields}


@router.get("", dependencies=READ, summary="The connections I can see")
async def list_connections(user: CurrentUserDep) -> List[Dict[str, Any]]:
    with _http():
        return await _store.visible(user)


@router.post("/test", dependencies=WRITE, summary="Test a connection without saving it")
async def test_unsaved(body: TestIn, root: SourcePathDep) -> Dict[str, Any]:
    with _http():
        return await _test(body.kind, body.config, body.credentials, Path(root))


@router.post(
    "", dependencies=WRITE, status_code=201, summary="Register a connection (tested first)"
)
async def create_connection(
    body: ConnectionIn, user: CurrentUserDep, root: SourcePathDep
) -> Dict[str, Any]:
    with _http():
        tested = await _test(body.kind, body.config, body.credentials, Path(root))
        conn = await _store.create(name=body.name, kind=body.kind, scope=body.scope, owner=user,
                                   config=_public(body.kind, body.config), credential_mode=body.credential_mode,
                                   last_test={"ok": True, **tested})  # fmt: skip
        if body.credentials:
            secret = encrypt(body.credentials, allow_keychain=_keychain())
            await _store.add_credential(
                conn["id"], secret, user.id if body.credential_mode == "per_user" else None
            )
        return conn


@router.get(
    "/{connection_id}", dependencies=READ, summary="One connection, its bindings and versions"
)
async def get_connection(connection_id: str, user: CurrentUserDep) -> Dict[str, Any]:
    with _http():
        conn = await _store.require(connection_id, user, "browse")
        out = {**conn, "bindings": await _store.bindings(connection_id)}
        if conn["access"] == "manage":
            out["credentials"] = await _store.versions(connection_id)
        return out


@router.patch(
    "/{connection_id}", dependencies=WRITE, summary="Rename, re-point or share a connection"
)
async def patch_connection(
    connection_id: str, body: PatchIn, user: CurrentUserDep, root: SourcePathDep
) -> Dict[str, Any]:
    with _http():
        conn = await _store.require(connection_id, user, "manage")
        changes: Dict[str, Any] = {}
        if body.name:
            changes["name"] = body.name.strip()
        if body.scope and body.scope != conn["scope"]:
            if body.scope == "organization" and not user.has_permission("connection.manage"):
                raise ConnectError(
                    "Sharing with the organization takes connection.manage.", status=403
                )
            changes["scope"] = body.scope
        if body.config is not None:
            secret = await _store.credential(connection_id, user.id)
            values = decrypt(secret, allow_keychain=_keychain()) if secret else {}
            tested = await _test(
                conn["kind"], body.config, values, Path(root)
            )  # re-pointed: tested again
            changes["config"] = _public(conn["kind"], body.config)
            changes["last_test"] = {"ok": True, **tested}
        return await _store.update(connection_id, **changes)


@router.post("/{connection_id}/test", dependencies=WRITE, summary="Test a registered connection")
async def test_connection(
    connection_id: str, user: CurrentUserDep, root: SourcePathDep
) -> Dict[str, Any]:
    with _http():
        conn = await _store.require(connection_id, user, "use")
        secret = await _store.credential(connection_id, user.id)
        values = decrypt(secret, allow_keychain=_keychain()) if secret else {}
        try:
            tested = {"ok": True, **await _test(conn["kind"], conn["config"], values, Path(root))}
        except CONNECT_ERRORS as e:
            tested = {"ok": False, "error": message_of(e)}
        await _store.update(connection_id, last_test=tested)
        return tested


@router.post("/{connection_id}/credentials", dependencies=WRITE,
             summary="A new credential version: tested, then activated (the previous one kept)")  # fmt: skip
async def new_credentials(
    connection_id: str, body: CredentialsIn, user: CurrentUserDep, root: SourcePathDep
) -> Dict[str, Any]:
    with _http():
        need = "use" if body.mine else "manage"
        conn = await _store.require(connection_id, user, need)
        if body.mine and conn["credential_mode"] != "per_user":
            raise ConnectError("This connection has one shared credential.", status=409)
        if body.reference:
            from ducta_server.connect.secrets.backends import allowed, reference, resolve

            backend, _, locator = body.reference.partition(":")
            stored = reference(backend, locator)
            allowed(backend, locator, user.has_permission("connection.manage"))
            await _test(
                conn["kind"], conn["config"], await asyncio.to_thread(resolve, stored), Path(root)
            )
            version = await _store.add_credential(
                connection_id, stored, user.id if body.mine else None
            )
            return {"version": version, "active": True, "reference": True}
        await _test(conn["kind"], conn["config"], body.credentials, Path(root))
        secret = encrypt(body.credentials, allow_keychain=_keychain())
        version = await _store.add_credential(connection_id, secret, user.id if body.mine else None)
        return {"version": version, "active": True}


@router.post("/{connection_id}/credentials/destroy-previous", dependencies=WRITE,
             summary="Destroy the previous credential versions kept for rollback")  # fmt: skip
async def destroy_previous(connection_id: str, user: CurrentUserDep) -> Dict[str, Any]:
    with _http():
        await _store.require(connection_id, user, "manage")
        return {"destroyed": await _store.destroy_previous(connection_id)}


@router.get(
    "/{connection_id}/grants", dependencies=READ, summary="Who may browse, use or manage it"
)
async def list_grants(connection_id: str, user: CurrentUserDep) -> List[Dict[str, Any]]:
    with _http():
        await _store.require(connection_id, user, "manage")
        return await _store.grants(connection_id)


@router.put(
    "/{connection_id}/grants/{username}", dependencies=WRITE, summary="Grant a person access"
)
async def put_grant(
    connection_id: str, username: str, body: GrantIn, user: CurrentUserDep
) -> Dict[str, Any]:
    with _http():
        await _store.require(connection_id, user, "manage")
        return await _store.grant(connection_id, username, body.permission, user.username)


@router.delete("/{connection_id}/grants/{username}", dependencies=WRITE, status_code=204,
               summary="Revoke a person's access")  # fmt: skip
async def delete_grant(connection_id: str, username: str, user: CurrentUserDep) -> None:
    with _http():
        await _store.require(connection_id, user, "manage")
        if not await _store.revoke_grant(connection_id, username):
            raise ConnectError(f"{username} has no grant here.", status=404)


@router.post("/{connection_id}/{action}", dependencies=WRITE,
             summary="Suspend, resume or retire a connection")  # fmt: skip
async def life_cycle(
    connection_id: str, action: Literal["suspend", "resume", "retire"], user: CurrentUserDep
) -> Dict[str, Any]:
    with _http():
        conn = await _store.require(connection_id, user, "manage")
        if action == "retire":
            if await _store.bindings(connection_id):
                raise ConnectError(
                    "Revoke every project's binding before retiring the connection.", status=409
                )
            await _store.add_credential(connection_id, None)
            await _store.destroy_previous(connection_id)
            return await _store.update(connection_id, status="retired")
        if conn["status"] == "retired":
            raise ConnectError("A retired connection stays retired.", status=409)
        return await _store.update(
            connection_id, status="suspended" if action == "suspend" else "registered"
        )


@router.get("/{connection_id}/browse", dependencies=READ, summary="Schemas, or a schema's tables")
async def browse(connection_id: str, user: CurrentUserDep, root: SourcePathDep,
                 schema: Optional[str] = Query(default=None, max_length=128)) -> Dict[str, Any]:  # fmt: skip
    with _http():
        conn = await _store.require(connection_id, user, "browse")
        if conn["status"] != "registered":
            raise ConnectError(f"The connection is {conn['status']}.", status=409)
        secret = await _store.credential(connection_id, user.id)
        values = decrypt(secret, allow_keychain=_keychain()) if secret else {}

        def run() -> Dict[str, Any]:
            connector = connectors.open_connector(
                conn["kind"], {**conn["config"], **values}, Path(root)
            )
            try:
                if schema is None:
                    return {"schemas": connector.list_schemas()}
                return {"schema": schema, "tables": connector.list_tables(schema)}
            finally:
                connector.close()

        return await asyncio.to_thread(run)
