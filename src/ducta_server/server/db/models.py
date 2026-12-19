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

The tables of the server's database, one class each: executions and their logs; users
and project members; CONNECT's sources and connections (credentials encrypted, grants,
access log); UNDERSTAND's profiles, relationships and semantic revisions; the analyst's
conversations and audit; the agents' goals, tasks, artifacts and decisions; data
products, dashboards and tile snapshots. Records described as append-only are inserted
and never changed. A new table needs a migration in ``migrations/versions/``.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, cast

from sqlalchemy import BigInteger, Boolean, Float, ForeignKey, Index, Integer, Text, event
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ducta_server.server.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ExecutionRow(Base):
    """Persistent record of a single pipeline execution."""

    __tablename__ = "executions"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    pipeline_name: Mapped[str] = mapped_column(Text, nullable=False)
    user_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True, index=True)
    env: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    dry_run: Mapped[bool] = mapped_column(Boolean, default=False)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(nullable=True, index=True)
    exit_code: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    duration_secs: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    model_version: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sweep_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True, index=True)
    sweep_index: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    logs: Mapped[List["ExecutionLogRow"]] = relationship(
        "ExecutionLogRow",
        back_populates="execution",
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="select",
    )

    __table_args__ = (Index("ix_executions_pipeline_env", "pipeline_name", "env"),)


# ---------------------------------------------------------------------------
# Execution logs
# ---------------------------------------------------------------------------


class ExecutionLogRow(Base):
    """One log line emitted during a pipeline execution."""

    __tablename__ = "execution_logs"

    # INTEGER on SQLite: only that type autoincrements there (as the migration declares it).
    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True
    )
    execution_id: Mapped[str] = mapped_column(
        Text, ForeignKey("executions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ts: Mapped[datetime] = mapped_column(nullable=False, index=True)
    level: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    # JSON stored as text for SQLite/PostgreSQL compatibility
    _extra_json: Mapped[Optional[str]] = mapped_column("extra", Text, nullable=True)

    execution: Mapped["ExecutionRow"] = relationship("ExecutionRow", back_populates="logs")

    @property
    def extra(self) -> Dict[str, Any]:
        if self._extra_json:
            try:
                return cast(Dict[str, Any], json.loads(self._extra_json))
            except (json.JSONDecodeError, TypeError):
                return {}
        return {}

    @extra.setter
    def extra(self, value: Dict[str, Any]) -> None:
        self._extra_json = json.dumps(value) if value else None


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------


class UserRow(Base):
    """Application user account stored in the database."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    username: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    email: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    # Roles stored as JSON text array for SQLite+PostgreSQL compatibility
    _roles_json: Mapped[str] = mapped_column("roles", Text, nullable=False, default="[]")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow, onupdate=_utcnow)

    @property
    def roles(self) -> List[str]:
        try:
            return cast(List[str], json.loads(self._roles_json))
        except (json.JSONDecodeError, TypeError):
            return []

    @roles.setter
    def roles(self, value: List[str]) -> None:
        self._roles_json = json.dumps(value)


@event.listens_for(UserRow, "before_insert")
def _set_user_created_at(_mapper, _connection, target: UserRow) -> None:  # noqa: ARG001
    if target.created_at is None:
        target.created_at = _utcnow()
    if target.updated_at is None:
        target.updated_at = _utcnow()


# ---------------------------------------------------------------------------
# CONNECT: the data sources of a project
# ---------------------------------------------------------------------------


class SourceRow(Base):
    """A data source a person connected to a project: an uploaded file or a database."""

    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    project_id: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    #: The identifier the catalog uses (``sources.<slug>``): unique in its project.
    slug: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    owner_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    owner_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="draft")
    _config_json: Mapped[str] = mapped_column("config", Text, nullable=False, default="{}")
    #: Fernet ciphertext of the credentials (``ducta_server.connect.secrets``), never plain.
    secret: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    _details_json: Mapped[str] = mapped_column("metadata", Text, nullable=False, default="{}")
    #: The connection this source binds to the project; None for an upload.
    connection_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: What of the connection the project may use: ``{"schemas": [...], "tables": [...]}``.
    _scope_json: Mapped[str] = mapped_column("scope", Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow, onupdate=_utcnow)

    __table_args__ = (Index("ux_sources_project_slug", "project_id", "slug", unique=True),)

    @property
    def scope(self) -> Dict[str, Any]:
        try:
            return cast(Dict[str, Any], json.loads(self._scope_json or "{}"))
        except (json.JSONDecodeError, TypeError):
            return {}

    @scope.setter
    def scope(self, value: Dict[str, Any]) -> None:
        self._scope_json = json.dumps(value or {}, default=str)

    @property
    def config(self) -> Dict[str, Any]:
        try:
            return cast(Dict[str, Any], json.loads(self._config_json or "{}"))
        except (json.JSONDecodeError, TypeError):
            return {}

    @config.setter
    def config(self, value: Dict[str, Any]) -> None:
        self._config_json = json.dumps(value or {}, default=str)

    @property
    def details(self) -> Dict[str, Any]:
        """Columns, rows, the detected file options, the catalog datasets, the last error."""
        try:
            return cast(Dict[str, Any], json.loads(self._details_json or "{}"))
        except (json.JSONDecodeError, TypeError):
            return {}

    @details.setter
    def details(self, value: Dict[str, Any]) -> None:
        self._details_json = json.dumps(value or {}, default=str)


class _JsonColumns:
    """``body``-style JSON text columns read and written as dicts or lists."""

    @staticmethod
    def _load(text: Optional[str], default: Any) -> Any:
        try:
            return json.loads(text) if text else default
        except (json.JSONDecodeError, TypeError):
            return default


class DatasetProfileRow(Base):
    """One profile of a dataset (UNDERSTAND): written once, never changed."""

    __tablename__ = "dataset_profiles"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    project_id: Mapped[str] = mapped_column(Text, nullable=False)
    dataset: Mapped[str] = mapped_column(Text, nullable=False)
    env: Mapped[str] = mapped_column(Text, nullable=False)
    fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    sampled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    _profile_json: Mapped[str] = mapped_column("profile", Text, nullable=False)
    created_by: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)

    __table_args__ = (
        Index("ix_dataset_profiles_lookup", "project_id", "dataset", "env", "created_at"),
    )

    @property
    def profile(self) -> Dict[str, Any]:
        return cast(Dict[str, Any], _JsonColumns._load(self._profile_json, {}))

    @profile.setter
    def profile(self, value: Dict[str, Any]) -> None:
        self._profile_json = json.dumps(value, default=str)


class RelationshipRow(Base):
    """A relationship between two datasets: suggested, then confirmed or rejected by a person."""

    __tablename__ = "relationships"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    project_id: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    from_dataset: Mapped[str] = mapped_column(Text, nullable=False)
    from_column: Mapped[str] = mapped_column(Text, nullable=False)
    to_dataset: Mapped[str] = mapped_column(Text, nullable=False)
    to_column: Mapped[str] = mapped_column(Text, nullable=False)
    cardinality: Mapped[str] = mapped_column(Text, nullable=False, default="many_to_one")
    status: Mapped[str] = mapped_column(Text, nullable=False, default="suggested")
    origin: Mapped[str] = mapped_column(Text, nullable=False, default="discovery")
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    _evidence_json: Mapped[str] = mapped_column("evidence", Text, nullable=False, default="[]")
    model: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)
    decided_by: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index(
            "ux_relationships_pair",
            "project_id", "from_dataset", "from_column", "to_dataset", "to_column",
            unique=True,
        ),
    )  # fmt: skip

    @property
    def evidence(self) -> List[str]:
        return cast(List[str], _JsonColumns._load(self._evidence_json, []))

    @evidence.setter
    def evidence(self, value: List[str]) -> None:
        self._evidence_json = json.dumps(list(value or []))


class SemanticObjectRow(Base):
    """A definition of the semantic model: its identity and which revisions count."""

    __tablename__ = "semantic_objects"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    project_id: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    #: Lower-cased name: one definition per name and kind in a project.
    key: Mapped[str] = mapped_column(Text, nullable=False)
    current_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    approved_revision: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    #: active | deprecated | stale
    state: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow)

    __table_args__ = (Index("ux_semantic_objects_name", "project_id", "kind", "key", unique=True),)


class SemanticRevisionRow(Base):
    """One version of a definition. Inserted, then only its decision is ever recorded."""

    __tablename__ = "semantic_revisions"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    object_id: Mapped[str] = mapped_column(
        Text, ForeignKey("semantic_objects.id", ondelete="CASCADE"), nullable=False
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    _body_json: Mapped[str] = mapped_column("body", Text, nullable=False)
    #: user | ai | profile | discovery
    origin: Mapped[str] = mapped_column(Text, nullable=False, default="user")
    provider: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    model: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    author_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    author_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: draft | suggested | approved | rejected
    status: Mapped[str] = mapped_column(Text, nullable=False)
    decided_by: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(nullable=True)
    decision_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)

    __table_args__ = (Index("ux_semantic_revisions_number", "object_id", "number", unique=True),)

    @property
    def body(self) -> Dict[str, Any]:
        return cast(Dict[str, Any], _JsonColumns._load(self._body_json, {}))

    @body.setter
    def body(self, value: Dict[str, Any]) -> None:
        self._body_json = json.dumps(value, default=str, sort_keys=True)


class AnalystConversationRow(Base):
    """A conversation with the analyst: one person's, in one project."""

    __tablename__ = "analyst_conversations"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    project_id: Mapped[str] = mapped_column(Text, nullable=False)
    organization_id: Mapped[str] = mapped_column(Text, nullable=False, default="org_default")
    user_id: Mapped[str] = mapped_column(Text, nullable=False)
    username: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow)

    __table_args__ = (
        Index("ix_analyst_conversations_owner", "project_id", "user_id", "updated_at"),
    )


class AnalystMessageRow(Base):
    """One question of a conversation and the answer it got."""

    __tablename__ = "analyst_messages"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        Text, ForeignKey("analyst_conversations.id", ondelete="CASCADE"), nullable=False
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    #: answered | clarify | unsupported | refused | forbidden | error
    status: Mapped[str] = mapped_column(Text, nullable=False)
    _answer_json: Mapped[str] = mapped_column("answer", Text, nullable=False, default="{}")
    audit_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)

    __table_args__ = (
        Index("ux_analyst_messages_number", "conversation_id", "number", unique=True),
    )

    @property
    def answer(self) -> Dict[str, Any]:
        return cast(Dict[str, Any], _JsonColumns._load(self._answer_json, {}))

    @answer.setter
    def answer(self, value: Dict[str, Any]) -> None:
        self._answer_json = json.dumps(value, default=str)


class AnalystAuditRow(Base):
    """Every question put to the analyst, answered or not. Inserted, never changed."""

    __tablename__ = "analyst_audit"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    project_id: Mapped[str] = mapped_column(Text, nullable=False)
    organization_id: Mapped[str] = mapped_column(Text, nullable=False, default="org_default")
    user_id: Mapped[str] = mapped_column(Text, nullable=False)
    username: Mapped[str] = mapped_column(Text, nullable=False)
    conversation_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    analyst: Mapped[str] = mapped_column(Text, nullable=False)
    env: Mapped[str] = mapped_column(Text, nullable=False)
    #: None for a plan sent without a question (``POST /analyst/query``).
    question: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    provider: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    model: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sql: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    rows: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    #: interpretation, plan, checks, datasets, hashes.
    _details_json: Mapped[str] = mapped_column("details", Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)

    __table_args__ = (Index("ix_analyst_audit_project", "project_id", "created_at"),)

    @property
    def details(self) -> Dict[str, Any]:
        return cast(Dict[str, Any], _JsonColumns._load(self._details_json, {}))

    @details.setter
    def details(self, value: Dict[str, Any]) -> None:
        self._details_json = json.dumps(value, default=str)


# ── agents: the task ledger ──────────────────────────────────────────────────


class AgentGoalRow(Base):
    """A goal; ``data`` holds the goal as :class:`ducta_server.agents.ledger.Goal` writes it."""

    __tablename__ = "agent_goals"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    project_id: Mapped[str] = mapped_column(Text, nullable=False)
    organization_id: Mapped[str] = mapped_column(Text, nullable=False, default="org_default")
    user_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    state: Mapped[str] = mapped_column(Text, nullable=False)
    data: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow, onupdate=_utcnow)

    __table_args__ = (Index("ix_agent_goals_project", "project_id", "updated_at"),)


class _AgentRecord:
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    goal_id: Mapped[str] = mapped_column(
        Text, ForeignKey("agent_goals.id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)


class AgentTaskRow(_AgentRecord, Base):
    """A task; written when it starts and once more when it finishes, never after."""

    __tablename__ = "agent_tasks"
    __table_args__ = (Index("ix_agent_tasks_goal", "goal_id", "seq"),)


class AgentArtifactRow(_AgentRecord, Base):
    """An artifact a specialist produced (or the goal's request). Inserted, never changed."""

    __tablename__ = "agent_artifacts"
    __table_args__ = (Index("ix_agent_artifacts_goal", "goal_id", "seq"),)


class AgentDecisionRow(_AgentRecord, Base):
    """A person's decision at a gate. Inserted, never changed."""

    __tablename__ = "agent_decisions"
    __table_args__ = (Index("ix_agent_decisions_goal", "goal_id", "seq"),)


class ProjectMemberRow(Base):
    """A person's role in one project, on top of their global roles."""

    __tablename__ = "project_members"

    user_id: Mapped[str] = mapped_column(
        Text, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    project_id: Mapped[str] = mapped_column(Text, primary_key=True)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    granted_by: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)

    __table_args__ = (Index("ix_project_members_project", "project_id"),)


# ── connections ──────────────────────────────────────────────────────────────


class ConnectionRow(Base):
    """How to reach a system, without secrets: personal (its owner's) or the organization's."""

    __tablename__ = "connections"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    slug: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    #: ``personal`` | ``organization``
    scope: Mapped[str] = mapped_column(Text, nullable=False, default="personal")
    owner_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    owner_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    config: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    #: ``shared`` (one credential) | ``per_user`` (each person's own)
    credential_mode: Mapped[str] = mapped_column(Text, nullable=False, default="shared")
    #: ``registered`` | ``suspended`` | ``retired``
    status: Mapped[str] = mapped_column(Text, nullable=False, default="registered")
    last_test: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow, onupdate=_utcnow)

    __table_args__ = (Index("ux_connections_owner_slug", "scope", "owner_id", "slug", unique=True),)


class ConnectionCredentialRow(Base):
    """A versioned, encrypted credential; ``user_id`` set for a per-user one."""

    __tablename__ = "connection_credentials"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    connection_id: Mapped[str] = mapped_column(
        Text, ForeignKey("connections.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    ciphertext: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: ``active`` | ``previous`` (kept for rollback) | ``destroyed``
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)

    __table_args__ = (
        Index("ix_connection_credentials_conn", "connection_id", "user_id", "version"),
    )


class ConnectionGrantRow(Base):
    """Who may see (``browse``), bind (``use``) or manage an organization connection."""

    __tablename__ = "connection_grants"

    connection_id: Mapped[str] = mapped_column(
        Text, ForeignKey("connections.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    permission: Mapped[str] = mapped_column(Text, nullable=False)
    granted_by: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)


class SourceAccessRow(Base):
    """One read of a source by a person (browse, preview, sample, import). Never changed."""

    __tablename__ = "source_access_log"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    project_id: Mapped[str] = mapped_column(Text, nullable=False)
    source_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    connection_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    user_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    username: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    ref: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    outcome: Mapped[str] = mapped_column(Text, nullable=False, default="ok")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)

    __table_args__ = (Index("ix_source_access_project", "project_id", "created_at"),)


# ── Horizon 2: data products, dashboards, snapshots ──────────────────────────


class DataProductRow(Base):
    """A certified output published for analysis: owner, definitions, freshness."""

    __tablename__ = "data_products"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    project_id: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    dataset: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    data: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    status: Mapped[str] = mapped_column(Text, nullable=False, default="published")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow, onupdate=_utcnow)


class DashboardRow(Base):
    """Tiles (questions over data products), refreshed when their products are certified."""

    __tablename__ = "dashboards"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    project_id: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    data: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow, onupdate=_utcnow)


class TileSnapshotRow(Base):
    """A tile's answer as computed on one certified run. Inserted, never changed."""

    __tablename__ = "tile_snapshots"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    dashboard_id: Mapped[str] = mapped_column(
        Text, ForeignKey("dashboards.id", ondelete="CASCADE"), nullable=False
    )
    tile_id: Mapped[str] = mapped_column(Text, nullable=False)
    run_id: Mapped[str] = mapped_column(Text, nullable=False)
    #: The environment it was computed in (None: taken before 0012, shown nowhere).
    env: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    answer: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)

    __table_args__ = (Index("ix_tile_snapshots_tile", "dashboard_id", "tile_id", "created_at"),)
