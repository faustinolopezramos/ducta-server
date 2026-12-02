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

Ducta's web server (part of the ``ducta-ai`` distribution): the REST/WebSocket API
and the web app. It runs Ducta's engine (the ``ducta`` distribution), which it
depends on at the same version.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ducta_ai import __version__

# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────
#
# Resolved lazily through PEP 562's module `__getattr__`, for the same reason
# the top-level `ducta` façade is (see `ducta/__init__.py`): these names were
# re-exported eagerly, so *any* import under `ducta_ai.server` executed this module
# and pulled the whole package in with it — auth (and therefore PyJWT), the
# database layer, the execution engine, every route module and the FastAPI app
# factory.
#
# That made `from ducta_ai.server.config import Settings` — a module whose only
# dependency is pydantic-settings — fail with `ModuleNotFoundError: No module
# named 'jwt'` on an install without the API extras. It also undid the
# deliberate laziness of `ducta_ai.server.main.__getattr__`, which exists so that
# importing the module does not build the app and tear down the process's
# logging configuration.
#
# Lazy resolution keeps `import ducta_ai.server` cheap; each name pays for what it
# touches, and raises the underlying ImportError naming the missing extra.

_PUBLIC_API: dict[str, str] = {
    # Auth
    "AuthService": "ducta_ai.server.auth",
    "UserStore": "ducta_ai.server.auth",
    "get_user_store": "ducta_ai.server.auth",
    # Configuration
    "Settings": "ducta_ai.server.config",
    "get_settings": "ducta_ai.server.config",
    # Core background services
    "ConfigLockManager": "ducta_ai.server.core",
    "GitSyncManager": "ducta_ai.server.core",
    # Database
    "get_db_session": "ducta_ai.server.db",
    "get_engine": "ducta_ai.server.db",
    "is_db_enabled": "ducta_ai.server.db",
    # Dependencies (FastAPI providers).
    #
    # `get_execution_manager` is deliberately the one from `dependencies`, which
    # reads the singleton off `request.app.state`, NOT the same-named factory in
    # `ducta_ai.server.execution.manager`. The eager façade imported both and silently
    # kept whichever came first — and listed the name twice in `__all__`. Naming
    # the module once here removes the ambiguity; import the factory from
    # `ducta_ai.server.execution.manager` directly if that is the one you want.
    "WebSocketAuthError": "ducta_ai.server.dependencies",
    "get_config_service": "ducta_ai.server.dependencies",
    "get_current_user": "ducta_ai.server.dependencies",
    "get_execution_manager": "ducta_ai.server.dependencies",
    "get_git_sync_manager": "ducta_ai.server.dependencies",
    "get_node_service": "ducta_ai.server.dependencies",
    "get_source_path": "ducta_ai.server.dependencies",
    "get_workspace_manager": "ducta_ai.server.dependencies",
    "require_permission": "ducta_ai.server.dependencies",
    "resolve_websocket_user": "ducta_ai.server.dependencies",
    # Exceptions
    "AuthenticationError": "ducta_ai.server.exceptions",
    "ConcurrencyError": "ducta_ai.projects.store.errors",
    "ConfigFileNotFoundError": "ducta_ai.projects.store.errors",
    "ConfigValidationError": "ducta_ai.projects.store.errors",
    "ConflictError": "ducta_ai.projects.store.errors",
    "StoreError": "ducta_ai.projects.store.errors",
    "ExecutionError": "ducta_ai.server.exceptions",
    "ExecutionNotFoundError": "ducta_ai.server.exceptions",
    "ExpiredTokenError": "ducta_ai.server.exceptions",
    "InvalidTokenError": "ducta_ai.server.exceptions",
    "NodeNotFoundError": "ducta_ai.projects.store.errors",
    "NotFoundError": "ducta_ai.projects.store.errors",
    "PipelineNotFoundError": "ducta_ai.projects.store.errors",
    "ProjectAlreadyExistsError": "ducta_ai.projects.store.errors",
    "ProjectNotFoundError": "ducta_ai.projects.store.errors",
    "SyntaxValidationError": "ducta_ai.projects.store.errors",
    "ValidationError": "ducta_ai.projects.store.errors",
    "WorkspaceNotFoundError": "ducta_ai.projects.store.errors",
    # Execution
    "ExecutionManager": "ducta_ai.server.execution",
    # App factory
    "create_app": "ducta_ai.server.main",
    "warn_if_insecure_exposure": "ducta_ai.server.main",
    # Middleware
    "RateLimitMiddleware": "ducta_ai.server.middleware",
    "register_middleware": "ducta_ai.server.middleware",
    # Models
    "BlameLine": "ducta_ai.server.models",
    "CommitInfo": "ducta_ai.server.models",
    "ConfigFileResponse": "ducta_ai.server.models",
    "ConfigValidationResponse": "ducta_ai.server.models",
    "DiffResponse": "ducta_ai.server.models",
    "ExecutionResponse": "ducta_ai.server.models",
    "ExecutionStatus": "ducta_ai.server.models",
    "GitCommitRequest": "ducta_ai.server.models",
    "GitCommitResponse": "ducta_ai.server.models",
    "GitStageRequest": "ducta_ai.server.models",
    "GitStageResponse": "ducta_ai.server.models",
    "LoginRequest": "ducta_ai.server.models",
    "TokenResponse": "ducta_ai.server.models",
    "User": "ducta_ai.server.models",
    # Repositories
    "ConfigRepository": "ducta_ai.server.repositories",
    "NodeRepository": "ducta_ai.server.repositories",
    "ProjectRepository": "ducta_ai.server.repositories",
    # Routes
    "register_routes": "ducta_ai.server.routes",
    # Services
    "ConfigService": "ducta_ai.server.services",
    "NodeSchemaService": "ducta_ai.server.services",
    "NodeService": "ducta_ai.server.services",
    "ProjectService": "ducta_ai.server.services",
    # Source resolution
    "ResolvedSource": "ducta_ai.server.source",
    "SourceInfo": "ducta_ai.server.source",
    "SourceResolver": "ducta_ai.server.source",
    # Version control adapters
    # Workspace
    "WorkspaceManager": "ducta_ai.server.workspace",
}

if TYPE_CHECKING:  # pragma: no cover - for type checkers and IDE completion
    from ducta_ai.engine.edit import (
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
    from ducta_ai.server.auth import AuthService, UserStore, get_user_store
    from ducta_ai.server.config import Settings, get_settings
    from ducta_ai.server.core import ConfigLockManager, GitSyncManager
    from ducta_ai.server.db import get_db_session, get_engine, is_db_enabled
    from ducta_ai.server.dependencies import (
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
    from ducta_ai.server.exceptions import (
        AuthenticationError,
        ExecutionError,
        ExecutionNotFoundError,
        ExpiredTokenError,
        InvalidTokenError,
    )
    from ducta_ai.server.execution import ExecutionManager
    from ducta_ai.server.main import create_app, warn_if_insecure_exposure
    from ducta_ai.server.middleware import RateLimitMiddleware, register_middleware
    from ducta_ai.server.models import (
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
    from ducta_ai.server.repositories import (
        ConfigRepository,
        NodeRepository,
        ProjectRepository,
    )
    from ducta_ai.server.routes import register_routes
    from ducta_ai.server.services import (
        ConfigService,
        NodeSchemaService,
        NodeService,
        ProjectService,
    )
    from ducta_ai.server.source import ResolvedSource, SourceInfo, SourceResolver
    from ducta_ai.server.workspace import WorkspaceManager


def __getattr__(name: str) -> Any:
    """Resolve a public name on first access (PEP 562)."""
    module_path = _PUBLIC_API.get(name)
    if module_path is None:
        raise AttributeError(f"module 'ducta_ai.server' has no attribute {name!r}")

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
