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

Connections managed apart from projects (ADR 0003 §1–§5): connections, versioned
credentials, grants, the access log; a project source binds a connection (with a scope).

Every database source a project had becomes its owner's *personal* connection, its
credential version 1, and the source the binding — same slug, so no catalog dataset
and no pipeline changes. The secret moves to the connection: one place only.
"""

from __future__ import annotations

import json
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def _created() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


def upgrade() -> None:
    op.create_table(
        "connections",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False, server_default="personal"),
        sa.Column("owner_id", sa.Text(), nullable=True),
        sa.Column("owner_name", sa.Text(), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("config", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("credential_mode", sa.Text(), nullable=False, server_default="shared"),
        sa.Column("status", sa.Text(), nullable=False, server_default="registered"),
        sa.Column("last_test", sa.Text(), nullable=False, server_default="{}"),
        _created(),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ux_connections_owner_slug", "connections", ["scope", "owner_id", "slug"], unique=True
    )
    op.create_table(
        "connection_credentials",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("connection_id", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("ciphertext", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="active"),
        _created(),
        sa.ForeignKeyConstraint(["connection_id"], ["connections.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_connection_credentials_conn", "connection_credentials",
                    ["connection_id", "user_id", "version"])  # fmt: skip
    op.create_table(
        "connection_grants",
        sa.Column("connection_id", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("permission", sa.Text(), nullable=False),
        sa.Column("granted_by", sa.Text(), nullable=True),
        _created(),
        sa.ForeignKeyConstraint(["connection_id"], ["connections.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("connection_id", "user_id"),
    )
    op.create_table(
        "source_access_log",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("project_id", sa.Text(), nullable=False),
        sa.Column("source_id", sa.Text(), nullable=True),
        sa.Column("connection_id", sa.Text(), nullable=True),
        sa.Column("user_id", sa.Text(), nullable=True),
        sa.Column("username", sa.Text(), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("ref", sa.Text(), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=False, server_default="ok"),
        _created(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_source_access_project", "source_access_log", ["project_id", "created_at"])
    with op.batch_alter_table("sources") as batch:
        batch.add_column(sa.Column("connection_id", sa.Text(), nullable=True))
        batch.add_column(sa.Column("scope", sa.Text(), nullable=False, server_default="{}"))

    bind = op.get_bind()
    rows = bind.execute(sa.text(
        "SELECT id, slug, name, kind, owner_id, owner_name, config, secret FROM sources WHERE kind <> 'file'"
    )).fetchall()  # fmt: skip
    for row in rows:
        conn_id = uuid.uuid4().hex
        bind.execute(sa.text(
            "INSERT INTO connections (id, slug, name, scope, owner_id, owner_name, kind, config) "
            "VALUES (:id, :slug, :name, 'personal', :owner_id, :owner_name, :kind, :config)"
        ), {"id": conn_id, "slug": f"{row.slug}-{conn_id[:6]}", "name": row.name, "owner_id": row.owner_id,
            "owner_name": row.owner_name, "kind": row.kind, "config": row.config or "{}"})  # fmt: skip
        if row.secret:
            bind.execute(sa.text(
                "INSERT INTO connection_credentials (id, connection_id, version, ciphertext, status) "
                "VALUES (:id, :conn, 1, :secret, 'active')"
            ), {"id": uuid.uuid4().hex, "conn": conn_id, "secret": row.secret})  # fmt: skip
        bind.execute(sa.text(
            "UPDATE sources SET connection_id = :conn, secret = NULL, scope = :scope WHERE id = :id"
        ), {"conn": conn_id, "id": row.id, "scope": json.dumps({})})  # fmt: skip


def downgrade() -> None:
    with op.batch_alter_table("sources") as batch:
        batch.drop_column("scope")
        batch.drop_column("connection_id")
    op.drop_index("ix_source_access_project", table_name="source_access_log")
    op.drop_table("source_access_log")
    op.drop_table("connection_grants")
    op.drop_index("ix_connection_credentials_conn", table_name="connection_credentials")
    op.drop_table("connection_credentials")
    op.drop_index("ux_connections_owner_slug", table_name="connections")
    op.drop_table("connections")
