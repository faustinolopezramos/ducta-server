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

ducta-server's web server: the REST and WebSocket API and the web app it serves, on one
port. Pipelines run on Ducta (the ``ducta`` distribution, any patch release of the minor
this server is pinned to). ``README.md`` next to this file maps its folders.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ducta_server import __version__

# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────
#
# Resolved lazily through PEP 562's module `__getattr__`, for the same reason
# the top-level `ducta` façade is (see `ducta/__init__.py`): these names were
# re-exported eagerly, so *any* import under `ducta_server.server` executed this module
# and pulled the whole package in with it — auth (and therefore PyJWT), the
# database layer, the execution engine, every route module and the FastAPI app
# factory.
#
# That made `from ducta_server.server.config import Settings` — a module whose only
# dependency is pydantic-settings — fail with `ModuleNotFoundError: No module
# named 'jwt'` on an install without the API extras. It also undid the
# deliberate laziness of `ducta_server.server.main.__getattr__`, which exists so that
# importing the module does not build the app and tear down the process's
# logging configuration.
#
# Lazy resolution keeps `import ducta_server.server` cheap; each name pays for what it
# touches, and raises the underlying ImportError naming the missing extra.

_PUBLIC_API: dict[str, str] = {
    # Auth
    "AuthService": "ducta_server.server.auth",
    "UserStore": "ducta_server.server.auth",
    "get_user_store": "ducta_server.server.auth",
    # Configuration
    "Settings": "ducta_server.server.config",
    "get_settings": "ducta_server.server.config",
    # Core background services
    "ConfigLockManager": "ducta_server.server.core",
    "GitSyncManager": "ducta_server.server.core",
    # Database
    "get_db_session": "ducta_server.server.db",
    "get_engine": "ducta_server.server.db",
    "is_db_enabled": "ducta_server.server.db",
    # Dependencies (FastAPI providers).
    #
    # `get_execution_manager` is deliberately the one from `dependencies`, which
    # reads the singleton off `request.app.state`, NOT the same-named factory in
    # `ducta_server.server.execution.manager`. The eager façade imported both and silently
    # kept whichever came first — and listed the name twice in `__all__`. Naming
    # the module once here removes the ambiguity; import the factory from
    # `ducta_server.server.execution.manager` directly if that is the one you want.
    "WebSocketAuthError": "ducta_server.server.dependencies",
    "get_config_service": "ducta_server.server.dependencies",
    "get_current_user": "ducta_server.server.dependencies",
    "get_execution_manager": "ducta_server.server.dependencies",
    "get_git_sync_manager": "ducta_server.server.dependencies",
    "get_node_service": "ducta_server.server.dependencies",
    "get_source_path": "ducta_server.server.dependencies",
    "get_workspace_manager": "ducta_server.server.dependencies",
    "require_permission": "ducta_server.server.dependencies",
    "resolve_websocket_user": "ducta_server.server.dependencies",
    # Exceptions
    "AuthenticationError": "ducta_server.server.exceptions",
    "ConcurrencyError": "ducta_server.projects.store.errors",
    "ConfigFileNotFoundError": "ducta_server.projects.store.errors",
    "ConfigValidationError": "ducta_server.projects.store.errors",
    "ConflictError": "ducta_server.projects.store.errors",
    "StoreError": "ducta_server.projects.store.errors",
    "ExecutionError": "ducta_server.server.exceptions",
    "ExecutionNotFoundError": "ducta_server.server.exceptions",
    "ExpiredTokenError": "ducta_server.server.exceptions",
    "InvalidTokenError": "ducta_server.server.exceptions",
    "NodeNotFoundError": "ducta_server.projects.store.errors",
    "NotFoundError": "ducta_server.projects.store.errors",
    "PipelineNotFoundError": "ducta_server.projects.store.errors",
    "ProjectAlreadyExistsError": "ducta_server.projects.store.errors",
    "ProjectNotFoundError": "ducta_server.projects.store.errors",
    "SyntaxValidationError": "ducta_server.projects.store.errors",
    "ValidationError": "ducta_server.projects.store.errors",
    "WorkspaceNotFoundError": "ducta_server.projects.store.errors",
    # Execution
    "ExecutionManager": "ducta_server.server.execution",
    # App factory
    "create_app": "ducta_server.server.main",
    "warn_if_insecure_exposure": "ducta_server.server.main",
    # Middleware
    "RateLimitMiddleware": "ducta_server.server.middleware",
    "register_middleware": "ducta_server.server.middleware",
    # Models
    "BlameLine": "ducta_server.server.models",
    "CommitInfo": "ducta_server.server.models",
    "ConfigFileResponse": "ducta_server.server.models",
    "ConfigValidationResponse": "ducta_server.server.models",
    "DiffResponse": "ducta_server.server.models",
    "ExecutionResponse": "ducta_server.server.models",
    "ExecutionStatus": "ducta_server.server.models",
    "GitCommitRequest": "ducta_server.server.models",
    "GitCommitResponse": "ducta_server.server.models",
    "GitStageRequest": "ducta_server.server.models",
    "GitStageResponse": "ducta_server.server.models",
    "LoginRequest": "ducta_server.server.models",
    "TokenResponse": "ducta_server.server.models",
    "User": "ducta_server.server.models",
    # Repositories
    "ConfigRepository": "ducta_server.server.repositories",
    "NodeRepository": "ducta_server.server.repositories",
    "ProjectRepository": "ducta_server.server.repositories",
    # Routes
    "register_routes": "ducta_server.server.routes",
    # Services
    "ConfigService": "ducta_server.server.services",
    "NodeSchemaService": "ducta_server.server.services",
    "NodeService": "ducta_server.server.services",
    "ProjectService": "ducta_server.server.services",
    # Source resolution
    "ResolvedSource": "ducta_server.server.source",
    "SourceInfo": "ducta_server.server.source",
    "SourceResolver": "ducta_server.server.source",
    # Version control adapters
    # Workspace
    "WorkspaceManager": "ducta_server.server.workspace",
}

if TYPE_CHECKING:  # pragma: no cover - for type checkers and IDE completion
    from ducta_server.engine.edit import (
        ConcurrencyError,
        ConfigFileNotFoundError,
        ConfigValidationError,
        ConflictError,
        NodeNotFoundError,
        NotFoundError,
        PipelineNotFoundError,
        ProjectAlreadyExistsError,
        ProjectNotFoundError,
        StoreError,
        SyntaxValidationError,
        ValidationError,
        WorkspaceNotFoundError,
    )
    from ducta_server.server.auth import AuthService, UserStore, get_user_store
    from ducta_server.server.config import Settings, get_settings
    from ducta_server.server.core import ConfigLockManager, GitSyncManager
    from ducta_server.server.db import get_db_session, get_engine, is_db_enabled
    from ducta_server.server.dependencies import (
        WebSocketAuthError,
        get_config_service,
        get_current_user,
        get_execution_manager,
        get_git_sync_manager,
        get_node_service,
        get_source_path,
        get_workspace_manager,
        require_permission,
        resolve_websocket_user,
    )
    from ducta_server.server.exceptions import (
        AuthenticationError,
        ExecutionError,
        ExecutionNotFoundError,
        ExpiredTokenError,
        InvalidTokenError,
    )
    from ducta_server.server.execution import ExecutionManager
    from ducta_server.server.main import create_app, warn_if_insecure_exposure
    from ducta_server.server.middleware import RateLimitMiddleware, register_middleware
    from ducta_server.server.models import (
        BlameLine,
        CommitInfo,
        ConfigFileResponse,
        ConfigValidationResponse,
        DiffResponse,
        ExecutionResponse,
        ExecutionStatus,
        GitCommitRequest,
        GitCommitResponse,
        GitStageRequest,
        GitStageResponse,
        LoginRequest,
        TokenResponse,
        User,
    )
    from ducta_server.server.repositories import (
        ConfigRepository,
        NodeRepository,
        ProjectRepository,
    )
    from ducta_server.server.routes import register_routes
    from ducta_server.server.services import (
        ConfigService,
        NodeSchemaService,
        NodeService,
        ProjectService,
    )
    from ducta_server.server.source import ResolvedSource, SourceInfo, SourceResolver
    from ducta_server.server.workspace import WorkspaceManager


def __getattr__(name: str) -> Any:
    """Resolve a public name on first access (PEP 562)."""
    module_path = _PUBLIC_API.get(name)
    if module_path is None:
        raise AttributeError(f"module 'ducta_server.server' has no attribute {name!r}")

    import importlib

    return getattr(importlib.import_module(module_path), name)


def __dir__() -> list[str]:
    return sorted(__all__)


# Spelled out rather than derived from `_PUBLIC_API`, for the same reason the
# top-level façade does it: linters and IDEs read `__all__` statically, and a
# computed one makes every name in the TYPE_CHECKING block above look unused.
# `test_all_and_the_lazy_map_cannot_drift` keeps the two in step.


__all__ = [
    "__version__",
    "AuthService",
    "UserStore",
    "get_user_store",
    "Settings",
    "get_settings",
    "ConfigLockManager",
    "GitSyncManager",
    "get_db_session",
    "get_engine",
    "is_db_enabled",
    "WebSocketAuthError",
    "get_config_service",
    "get_current_user",
    "get_execution_manager",
    "get_git_sync_manager",
    "get_node_service",
    "get_source_path",
    "get_workspace_manager",
    "require_permission",
    "resolve_websocket_user",
    "AuthenticationError",
    "ConcurrencyError",
    "ConfigFileNotFoundError",
    "ConfigValidationError",
    "ConflictError",
    "StoreError",
    "ExecutionError",
    "ExecutionNotFoundError",
    "ExpiredTokenError",
    "InvalidTokenError",
    "NodeNotFoundError",
    "NotFoundError",
    "PipelineNotFoundError",
    "ProjectAlreadyExistsError",
    "ProjectNotFoundError",
    "SyntaxValidationError",
    "ValidationError",
    "WorkspaceNotFoundError",
    "ExecutionManager",
    "create_app",
    "warn_if_insecure_exposure",
    "RateLimitMiddleware",
    "register_middleware",
    "BlameLine",
    "CommitInfo",
    "ConfigFileResponse",
    "ConfigValidationResponse",
    "DiffResponse",
    "ExecutionResponse",
    "ExecutionStatus",
    "GitCommitRequest",
    "GitCommitResponse",
    "GitStageRequest",
    "GitStageResponse",
    "LoginRequest",
    "TokenResponse",
    "User",
    "ConfigRepository",
    "NodeRepository",
    "ProjectRepository",
    "register_routes",
    "ConfigService",
    "NodeSchemaService",
    "NodeService",
    "ProjectService",
    "ResolvedSource",
    "SourceInfo",
    "SourceResolver",
    "WorkspaceManager",
]
