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

Accounts and what they may do: the signed-in :class:`User` (global roles, roles per
project, permissions), login and token models, and ``ROLE_PERMISSIONS``, the map from
each role to its permissions, with the permissions a role held in one project never
grants (``WORKSPACE_PERMISSIONS``).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, PrivateAttr, computed_field


class User(BaseModel):
    """Represents an authenticated user."""

    id: str = Field(description="Unique user identifier")
    username: str = Field(description="Username (login name)")
    email: str = Field(description="User email address")
    roles: List[str] = Field(
        default_factory=list,
        description="Assigned roles: admin | developer | viewer",
    )
    is_active: bool = Field(default=True, description="False if account is disabled")
    organization_id: str = Field(
        default="org_default", description="Multi-tenant organization context"
    )
    project_roles: Dict[str, List[str]] = Field(
        default_factory=dict,
        description="Roles held in single projects, on top of the global roles",
    )

    #: The project the current request is about, once ``require_permission`` has worked
    #: it out (``dependencies.request_project``): checks that name no project use it.
    _active_project: Optional[str] = PrivateAttr(default=None)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def project_permissions_by_id(self) -> Dict[str, List[str]]:
        """What each project role adds, by project: what the web app may offer there."""
        return {p: self.project_permissions(p) for p in self.project_roles}

    @computed_field  # type: ignore[prop-decorator]
    @property
    def permissions(self) -> List[str]:
        """What the roles allow — serialized, so `/api/auth/me` tells the UI what to show."""
        return _roles_to_permissions(self.roles)

    def project_permissions(self, project_id: Optional[str]) -> List[str]:
        """What the user may do in *project_id*: the global roles plus the roles held in
        that project."""
        held = [
            p
            for p in _roles_to_permissions(list(self.project_roles.get(project_id or "", [])))
            if p not in WORKSPACE_PERMISSIONS
        ]
        return list(dict.fromkeys(_roles_to_permissions(list(self.roles)) + held))

    def in_project(self, project_id: Optional[str]) -> "User":
        """This user for a request about *project_id* (None: about no single project)."""
        self._active_project = project_id
        return self

    def has_permission(self, permission: str, project_id: Optional[str] = None) -> bool:
        """Return True if this user has *permission* (in *project_id*, when given)."""
        project_id = project_id or self._active_project
        perms = self.project_permissions(project_id) if project_id else self.permissions

        if "*" in perms:
            return True
        return permission in perms


def is_admin(user: Any) -> bool:
    """Whether *user* holds every permission (``*``): the admin, whom ownership and
    limits do not restrict. Any object with ``permissions`` will do."""
    return "*" in (getattr(user, "permissions", None) or ())


class TokenResponse(BaseModel):
    """JWT token returned on successful login."""

    access_token: str = Field(description="Short-lived JWT access token")
    token_type: str = Field(default="bearer")
    expires_in: int = Field(description="Access token lifetime in seconds")
    user: User


class LoginRequest(BaseModel):
    """Request body for POST /api/auth/login."""

    username: str = Field(description="Username")
    password: str = Field(description="Plain-text password")


#: Running in a protected environment (``server.protected_environments``): a
#: permission of this platform; Ducta only says which environments are protected.
PROTECTED_PERMISSION = "pipeline.execute.protected"

# Map each role to its set of permissions.
# "admin" gets the wildcard "*" which matches any permission check.
# Running in a protected environment (server.protected_environments, prod
# by default) takes "pipeline.execute.protected": operators and admins have it,
# developers do not. Two permissions no built-in role but admin has:
# "data.write.protected" (changing a protected environment's data files through the
# API) and "model.promote.production" (changing what Production serves).
ROLE_PERMISSIONS: dict[str, List[str]] = {
    "admin": ["*"],
    "developer": [
        "workspace.read",
        "workspace.write",
        "config.read",
        "config.write",
        "pipeline.read",
        "pipeline.write",
        "pipeline.execute",
        "node.read",
        "node.write",
        "dataset.read",
        "dataset.write",
        "git.read",
        "git.write",
        "git.revert",
        "repository.read",
        "repository.write",
        "execution.read",
        "execution.write",
        "project.read",
        "project.write",
        "quality.read",
        "quality.run",
        "ingestion.read",
        "ingestion.write",
        "template.read",
        "template.write",
        "model.promote",
        "model.delete",
        # The values of the columns a dataset lists in metadata.pii (masked for others).
        "data.read.pii",
        # Draft pipelines with the server's model. Choosing that model and its
        # key ("ai.configure") is the admin's: a remote provider receives
        # project configuration.
        "ai.use",
        # Ducta Sentinel's incidents; acting on them is the operator's.
        "sentinel.read",
        # CONNECT: see the project's data sources, and add, import or remove them.
        "source.read",
        "source.write",
        # Connections of one's own (personal); organization ones need connection.manage.
        "connection.create",
        # UNDERSTAND: read profiles and definitions, profile and discover,
        # and propose definitions. Approving them is "semantic.approve" (not here).
        "understand.read",
        "understand.run",
        "semantic.write",
        # AI ANALYST: ask questions (the analyst's model answers them, under
        # the project's AI policy), and run a plan without a model. Reading the audit of
        # everyone's questions is "analyst.audit" (admin).
        "analyst.ask",
        "analyst.query",
    ],
    # Runs what is there — including in protected environments (prod) — and
    # handles its runs, but does not change projects or code.
    "operator": [
        "workspace.read",
        "project.read",
        "config.read",
        "pipeline.read",
        "pipeline.execute",
        "pipeline.execute.protected",
        # Rows of a protected environment (preview, failing rows), as running there.
        "data.read.protected",
        "node.read",
        "dataset.read",
        "git.read",
        "repository.read",
        "execution.read",
        "execution.write",
        "quality.read",
        "quality.run",
        "ingestion.read",
        "template.read",
        # Pause/resume Sentinel, resolve or ignore an incident, re-run (never in a
        # protected environment from there), ask for a proposal.
        "sentinel.read",
        "sentinel.manage",
        "source.read",
        # UNDERSTAND: profile and discover; approve definitions and confirm relationships
        # (someone else's: an author approves their own only as an admin).
        "understand.read",
        "understand.run",
        "semantic.approve",
        "analyst.ask",
        "analyst.query",
        # Certify a run's results at the end of a goal (signed by Ducta).
        "run.certify",
    ],
    # A person who sees no project until given a role in one: the global
    # role for teams that must not see each other's projects.
    "member": [
        "workspace.read",
    ],
    "viewer": [
        "workspace.read",
        "project.read",
        "config.read",
        "pipeline.read",
        "node.read",
        "dataset.read",
        "git.read",
        "repository.read",
        "execution.read",
        "quality.read",
        "ingestion.read",
        "template.read",
        "sentinel.read",
        "source.read",
        "understand.read",
        # The business user: asks the analyst; the answers use only approved definitions.
        "analyst.ask",
        "analyst.query",
    ],
}


#: What a role held in one project never grants: these act on the whole workspace (its
#: one Git repository, the members of a project), not on a project's files.
WORKSPACE_PERMISSIONS = frozenset(
    {"git.read", "git.write", "git.revert", "repository.read", "repository.write",
     "members.manage", "template.write", "connection.manage", "ai.configure"}
)  # fmt: skip


def _roles_to_permissions(roles: List[str]) -> List[str]:
    seen: dict[str, None] = {}
    for role in roles:
        for perm in ROLE_PERMISSIONS.get(role, []):
            seen[perm] = None
    return list(seen)
