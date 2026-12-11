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
"""

from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field, computed_field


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
        description="Roles held in single projects (ADR 0004 A), on top of the global roles",
    )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def permissions(self) -> List[str]:
        """What the roles allow — serialized, so `/api/auth/me` tells the UI what to show."""
        return _roles_to_permissions(self.roles)

    def project_permissions(self, project_id: Optional[str]) -> List[str]:
        """What the user may do in *project_id*: the global roles plus the roles held in
        that project (ADR 0004 A)."""
        roles = list(self.roles) + list(self.project_roles.get(project_id or "", []))
        return _roles_to_permissions(roles)

    def has_permission(self, permission: str, project_id: Optional[str] = None) -> bool:
        """Return True if this user has *permission* (in *project_id*, when given)."""
        perms = self.project_permissions(project_id) if project_id else self.permissions

        if "*" in perms:
            return True
        return permission in perms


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


#: Running in a protected environment (``governance.protected_environments``): a
#: permission of this platform; Ducta only says which environments are protected.
PROTECTED_PERMISSION = "pipeline.execute.protected"

# Map each role to its set of permissions.
# "admin" gets the wildcard "*" which matches any permission check.
# Running in a protected environment (governance.protected_environments, prod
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
        # UNDERSTAND (ADR 0003): read profiles and definitions, profile and discover,
        # and propose definitions. Approving them is "semantic.approve" (not here).
        "understand.read",
        "understand.run",
        "semantic.write",
        # AI ANALYST (ADR 0002, 0006): ask questions (the analyst's model answers them, under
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
        # Certify a run's results at the end of a goal (signed by Ducta, ADR 0004 C).
        "run.certify",
    ],
    # A person who sees no project until given a role in one (ADR 0004 A): the global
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


def _roles_to_permissions(roles: List[str]) -> List[str]:
    seen: dict[str, None] = {}
    for role in roles:
        for perm in ROLE_PERMISSIONS.get(role, []):
            seen[perm] = None
    return list(seen)
