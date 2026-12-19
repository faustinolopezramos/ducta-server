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

What routes ``Depends`` on. The current user (the JWT a password or SSO sign-in issued; with accounts off,
a local admin) with the roles they hold in the project the request is about;
:func:`require_permission`; the request's ``source`` resolved to a folder inside the
workspace (or a cloned Git URL, for who may bring code onto the server); and the
services, managers and locks bound to it. WebSocket handshakes are authenticated here too.
"""

from __future__ import annotations

import posixpath
from pathlib import Path
from typing import Annotated, Any, Dict, List, Optional, cast

from fastapi import Depends, HTTPException, Query, Request, WebSocket  # type: ignore
from fastapi.security import OAuth2PasswordBearer  # type: ignore

from ducta_server.server.config import Settings, get_settings
from ducta_server.server.core.git_sync import GitSyncManager
from ducta_server.server.core.locks import ConfigLockManager
from ducta_server.server.exceptions import (
    AuthenticationError,
    ExpiredTokenError,
    InvalidTokenError,
    http_error_on,
)
from ducta_server.server.execution.manager import ExecutionManager
from ducta_server.server.models.auth import User
from ducta_server.server.services.config_service import ConfigService
from ducta_server.server.services.node_service import NodeService
from ducta_server.server.source.models import ResolvedSource
from ducta_server.server.source.resolver import SourceResolver
from ducta_server.server.workspace.manager import WorkspaceManager

SettingsDep = Annotated[Settings, Depends(get_settings)]


oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/auth/login/form",
    auto_error=False,
)


def _dev_admin_user() -> User:
    """Synthetic admin user returned when authentication is disabled."""
    return User(
        id="dev-admin",
        username="dev-admin",
        email="dev@ducta.local",
        roles=["admin"],
    )


# ── Source path resolution (replaces workspace) ─────────────────────────────


def resolve_source(raw: str) -> ResolvedSource:
    """``SourceResolver.resolve`` with its failures mapped to HTTP errors:
    a bad path/URL is the caller's fault (400), a failed clone is ours (500)."""
    with http_error_on(400, ValueError), http_error_on(500, RuntimeError):
        return SourceResolver.resolve(raw)


#: Cloning a Git source fetches code the server will later import (preflight, runs),
#: so it is a write to the server's code base — not something a read role may do.
GIT_SOURCE_PERMISSION = "repository.write"


def check_git_source(raw: str, user: User) -> None:
    """Refuse a Git URL as a source unless the user may bring code onto the server."""
    if SourceResolver.is_git_url(raw.strip()) and not user.has_permission(GIT_SOURCE_PERMISSION):
        raise HTTPException(
            status_code=403,
            detail=f"Using a Git repository as a source requires '{GIT_SOURCE_PERMISSION}'",
        )


def get_source_path(
    request: Request,
    user: CurrentUserDep,
    source: Annotated[
        str | None,
        Query(description="Source path (local directory or Git URL)"),
    ] = None,
) -> Path:
    """Resolve and validate the source path provided per-request.

    Resolution order (first non-empty wins):
      1. ``?source=`` query parameter
      2. ``X-Source-Path`` request header
      3. ``DUCTA_WORKSPACE`` environment variable — set automatically by ``ducta-server ui``
         when it detects or receives a workspace path.

    This allows the UI to work without repeating the source on every request
    when the server was launched with ``ducta-server ui`` from a project directory.
    """
    import os

    requested = source or request.headers.get("X-Source-Path")
    if requested:
        # Only what the caller sent is checked: DUCTA_WORKSPACE is the operator's choice.
        check_git_source(requested, user)
    resolved_source = requested or os.environ.get("DUCTA_WORKSPACE")
    if not resolved_source:
        raise HTTPException(
            status_code=400,
            detail=(
                "Missing required 'source' query parameter or 'X-Source-Path' header. "
                "Provide a local directory path or Git repository URL "
                "via ?source= or the X-Source-Path request header."
            ),
        )

    resolved = resolve_source(resolved_source)

    request.state.source_path = resolved.path
    request.state.workspace_root = resolved.path
    return resolved.path


SourcePathDep = Annotated[Path, Depends(get_source_path)]


def get_optional_source_path(
    request: Request,
    user: CurrentUserDep,
    source: Annotated[
        str | None,
        Query(description="Source path (local directory or Git URL)"),
    ] = None,
) -> Path | None:
    """``get_source_path`` for routes that also work without one: None when no
    source was given (and no ``DUCTA_WORKSPACE``) or it does not resolve."""
    try:
        return get_source_path(request, user, source)
    except HTTPException:
        return None


OptionalSourcePathDep = Annotated[Optional[Path], Depends(get_optional_source_path)]


# Keep WorkspaceManager creation for routes that still use it (Git operations, etc.)
# It does not validate the project: it just wraps the resolved path.
def get_workspace_manager(path: SourcePathDep) -> WorkspaceManager:
    """Return a WorkspaceManager for the resolved source path."""
    return WorkspaceManager(path)


WorkspaceManagerDep = Annotated[WorkspaceManager, Depends(get_workspace_manager)]


def get_execution_manager(request: Request) -> ExecutionManager:
    """Return the application-wide singleton ExecutionManager instance."""
    return cast(ExecutionManager, request.app.state.execution_manager)


ExecutionManagerDep = Annotated[ExecutionManager, Depends(get_execution_manager)]


def get_git_sync_manager(path: SourcePathDep) -> GitSyncManager:
    """Return a GitSyncManager for the resolved source path."""
    return GitSyncManager(
        workspace_root=path,
        auto_commit=True,
        auto_commit_author="Ducta API",
        auto_commit_email="api@ducta.local",
    )


GitSyncManagerDep = Annotated[GitSyncManager, Depends(get_git_sync_manager)]


# ── Service layer dependencies ────────────────────────────────────────────────


def get_node_service(path: SourcePathDep) -> NodeService:
    return NodeService(root=path)


NodeServiceDep = Annotated[NodeService, Depends(get_node_service)]


def get_config_service(path: SourcePathDep) -> ConfigService:
    return ConfigService(root=path)


ConfigServiceDep = Annotated[ConfigService, Depends(get_config_service)]


def get_config_lock_manager(path: SourcePathDep) -> ConfigLockManager:
    """Return a ConfigLockManager for the resolved source path."""
    return ConfigLockManager(workspace_root=path)


ConfigLockManagerDep = Annotated[ConfigLockManager, Depends(get_config_lock_manager)]


async def _authenticate_token(token: str | None, settings: Settings) -> User:
    """Decode *token* and look up the corresponding user.

    Shared by the HTTP and WebSocket auth paths, which differ only in how
    they translate a failure into a transport-specific error.
    """
    if not settings.auth_enabled:
        return _dev_admin_user()

    if not token:
        raise AuthenticationError("Missing Authorization header or access_token cookie")

    from ducta_server.server.auth.service import get_auth_service
    from ducta_server.server.auth.users import get_user_store

    auth_svc = get_auth_service()
    try:
        payload = auth_svc.decode_access_token(token)
    except (ExpiredTokenError, InvalidTokenError) as exc:
        raise AuthenticationError(exc.message) from exc

    store = get_user_store()
    user = await store.get_by_id(payload["sub"])
    if user is None or not user.is_active:
        raise AuthenticationError("User not found or inactive")

    return user


async def get_current_user(
    request: Request,
    settings: SettingsDep,
    token: Annotated[str | None, Depends(oauth2_scheme)] = None,
) -> User:
    """Validate the Bearer token and return the corresponding User."""
    if not token:
        token = request.cookies.get("access_token")

    try:
        user = await _authenticate_token(token, settings)
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=401,
            detail=exc.message,
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = await _with_project_roles(user)
    request.state.current_user = user
    return user


async def _with_project_roles(user: User) -> User:
    """*user* with the roles they hold in single projects (none when the server runs
    without a database, or nobody has a project role)."""
    if "*" in user.permissions:
        return user
    try:
        from ducta_server.server.db.stores.member_store import MemberStore

        roles = await MemberStore().roles_of(user.id)
    except Exception:  # noqa: BLE001 — no database: global roles only, as before
        return user
    return user.model_copy(update={"project_roles": roles}) if roles else user


#: Routes whose ``project`` / ``project_id`` query parameter chooses the project they act
#: on (``for_project``). Anywhere else the parameter is not what the route reads, so it
#: cannot place a request in a project: ``/api/nodes?project=mine`` still lists every node.
_PROJECT_QUERY_ROUTES = (
    "/api/environments",
    "/api/executions",
    "/api/ingestion/",
    "/api/mlops/",
    "/api/quality/",
)
#: Request fields that name a workspace file: their project is where the file is.
_PATH_FIELDS = ("path", "file_path", "directory")


class _Outside(Exception):
    """The request reaches something no single project holds."""


def _project_folder(workspace: Path, rel: str) -> Optional[str]:
    """The project of *rel* inside *workspace*: ``projects/<id>/...`` (normalized as
    ``safe_path`` reads it: ``projects/A/../B`` is B); None for anything else."""
    parts = posixpath.normpath(str(rel).replace("\\", "/")).strip("/").split("/")
    if len(parts) >= 2 and parts[0] == "projects" and parts[1] not in ("", ".", ".."):
        return parts[1] if (workspace / "projects" / parts[1]).is_dir() else None
    return None


def _source_project(request: Request) -> tuple[Optional[Path], Optional[str], Optional[Path]]:
    """``(workspace folder, project, source folder)`` of the request's source: the project when the
    source is one (``projects/<id>`` or a project at the root), None for a workspace
    root. Raises :class:`_Outside` for a Git URL or a folder that cannot be resolved."""
    import os

    from ducta import find_project_root

    raw = (
        request.query_params.get("source")
        or request.headers.get("X-Source-Path")
        or os.environ.get("DUCTA_WORKSPACE")
    )
    if not raw:
        return None, None, None
    if SourceResolver.is_git_url(raw.strip()):
        raise _Outside()
    try:
        path = SourceResolver.resolve_local(raw)
        base = SourceResolver._confinement_base().resolve()
        rel = path.relative_to(base).parts
    except (ValueError, OSError) as exc:
        raise _Outside() from exc
    for i, part in enumerate(rel[:-1]):
        if part == "projects":
            return base / Path(*rel[: i + 1]).parent, rel[i + 1], path
    if find_project_root(path) == path and not (path / "projects").is_dir():
        return path, path.name, path
    if path == base or (path / "projects").is_dir():
        return path, None, path
    raise _Outside()


async def _json_body(request: Request) -> Dict[str, Any]:
    if "json" not in request.headers.get("content-type", ""):
        return {}
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 — not JSON: the route answers for it
        return {}
    return body if isinstance(body, dict) else {}


async def _records_project(request: Request, ids: List[str]) -> List[Optional[str]]:
    """The project of each execution *ids* names (None: unknown or no project)."""
    manager = getattr(request.app.state, "execution_manager", None)
    if manager is None:
        return [None] * len(ids)
    out: List[Optional[str]] = []
    for execution_id in ids:
        try:
            record = await manager.load_execution(str(execution_id))
        except Exception:  # noqa: BLE001 — unknown: the route says so
            out.append(None)
            continue
        out.append(getattr(record, "project_id", None))
    return out


async def request_project(request: Request) -> Optional[str]:
    """The one project a request is about, or None (:func:`request_projects`)."""
    return (await request_projects(request))[0]


async def request_projects(request: Request) -> tuple[Optional[str], set[str]]:
    """The one project a request is about, or None.

    A role held in a project applies only when *everything* the request names lies in
    that project: its source, ``project_id`` in the path, the files it reads or writes
    (query or JSON body), the runs it acts on, and a ``project`` query parameter on the
    routes that use it. Two projects, or anything outside one (a workspace file, a Git
    URL, a whole-workspace listing), and only the global roles count.

    Returns ``(that project or None, every project the request names)``.
    """
    try:
        workspace, source, folder = _source_project(request)
    except _Outside:
        return None, set()
    claims: List[Optional[str]] = [source] if source else []
    pinned = source is not None
    params = request.path_params
    body = await _json_body(request)
    root = workspace or Path(".")

    def claim_id(value: Any) -> None:
        nonlocal pinned
        name = str(value)
        if source == name or (workspace is not None and (root / "projects" / name).is_dir()):
            claims.append(name)
            pinned = True
        else:
            claims.append(None)  # a project this workspace does not have

    if params.get("project_id"):
        claim_id(params["project_id"])
    path = request.url.path
    for name in ("project_id", "project"):
        value = request.query_params.get(name)
        if value:
            if path.startswith(_PROJECT_QUERY_ROUTES):
                claim_id(value)
            elif value != source:
                claims.append(None)
    if body.get("project_id") and path.startswith("/api/schedules"):
        claim_id(body["project_id"])

    named: List[str] = [str(params[f]) for f in _PATH_FIELDS if params.get(f)]
    named += [str(request.query_params[f]) for f in _PATH_FIELDS if request.query_params.get(f)]
    for field in (*_PATH_FIELDS, "paths", "files"):
        value = body.get(field)
        named += [str(v) for v in (value if isinstance(value, list) else [value]) if v]
    for rel in named:
        found = source if source else _project_folder(root, rel)
        claims.append(found)
        pinned = pinned or found is not None

    runs = [params[k] for k in ("execution_id", "stream_execution_id") if params.get(k)]
    runs += [str(v) for v in body.get("execution_ids") or [] if v][:200]
    if runs:
        claims += await _records_project(request, runs)
        pinned = True
    if params.get("schedule_id") and folder is not None:
        from ducta_server.server.execution.scheduler import get_cron_scheduler

        sched = await get_cron_scheduler().get_schedule(str(params["schedule_id"]), str(folder))
        claims.append(getattr(sched, "project_id", None))
        pinned = True

    distinct = set(claims)
    projects = {c for c in distinct if c}
    if not pinned or len(distinct) != 1 or None in distinct:
        return None, projects
    return distinct.pop(), projects


async def _user_in_project(user: User, request: Request) -> User:
    """*user*, their checks now made in the project the request is about (if one).

    Whoever reads no project globally (the ``member`` role) is refused any request that
    names a project they hold no role in: ``workspace.read`` opened every project's files.
    """
    if user.in_project(None).has_permission("project.read"):
        return user.in_project(await request_project(request) if user.project_roles else None)
    project, named = await request_projects(request)
    foreign = sorted(p for p in named if not user.has_permission("project.read", p))
    if foreign:
        raise HTTPException(status_code=403, detail=f"No role in project '{foreign[0]}'")
    return user.in_project(project)


CurrentUserDep = Annotated[User, Depends(get_current_user)]


class WebSocketAuthError(Exception):
    """Raised when a WebSocket token is missing or invalid."""

    def __init__(self, reason: str, code: int = 1008) -> None:
        super().__init__(reason)
        self.reason = reason
        self.code = code


async def resolve_websocket_user(settings: Settings, token: str | None) -> User:
    """Validate a WebSocket JWT without mutating socket state."""
    try:
        return await _authenticate_token(token, settings)
    except AuthenticationError as exc:
        raise WebSocketAuthError(f"Unauthorized: {exc.message}") from exc


def extract_ws_token(websocket: WebSocket) -> str | None:
    """Pull the bearer token out of a WebSocket handshake (header or cookie)."""
    auth_header = websocket.headers.get("authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:]
    return websocket.cookies.get("access_token")


async def authenticate_websocket(
    websocket: WebSocket,
    settings: Settings,
    *,
    permission: str | None = None,
    project_id: str | None = None,
) -> User | None:
    """Full WebSocket handshake: origin check -> rate limit -> token extract ->
    auth -> permission check.

    Closes the socket with the appropriate code/reason and returns ``None`` on
    any failure; callers must ``return`` immediately when this returns ``None``.
    Shared by every WebSocket route that needs authenticated, rate-limited,
    origin-checked connections (execution log streaming).
    """
    from ducta_server.server.middleware.origin import websocket_origin_allowed

    if not await websocket_origin_allowed(websocket, settings):
        return None

    if settings.rate_limit_enabled:
        from ducta_server.server.middleware.rate_limit import (
            get_websocket_client_key,
            get_websocket_connection_limiter,
        )

        limiter = get_websocket_connection_limiter(settings)
        if not limiter.is_allowed(get_websocket_client_key(websocket)):
            await websocket.close(code=1013, reason="Rate limit exceeded")
            return None

    token = extract_ws_token(websocket)

    try:
        user = await resolve_websocket_user(settings, token)
    except WebSocketAuthError as exc:
        await websocket.close(code=exc.code, reason=exc.reason)
        return None

    user = await _with_project_roles(user)
    if permission and settings.auth_enabled and not user.has_permission(permission, project_id):
        await websocket.close(code=1008, reason="Forbidden: insufficient permissions")
        return None

    return user


def require_either_permission(first: str, second: str):  # noqa: ANN201
    """A FastAPI dependency that lets through a user holding *first* or *second* (a route
    whose own checks then decide which applies, such as a goal's gates)."""

    async def _check(user: CurrentUserDep, request: Request):
        user = await _user_in_project(user, request)
        if not (user.has_permission(first) or user.has_permission(second)):
            raise HTTPException(
                status_code=403,
                detail=f"Permission '{first}' or '{second}' required",
            )
        return user

    return _check


def require_permission(permission: str):  # noqa: ANN201
    """Return a FastAPI dependency that enforces a specific permission."""

    async def _check(user: CurrentUserDep, request: Request):
        # In a project, the user's role there counts too.
        user = await _user_in_project(user, request)
        if not user.has_permission(permission):
            raise HTTPException(
                status_code=403,
                detail=f"Permission '{permission}' required",
            )
        return user

    return _check
