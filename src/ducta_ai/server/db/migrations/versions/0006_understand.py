"""understand: dataset profiles, relationships, the semantic model and its revisions

UNDERSTAND (ADR 0003). Profiles and revisions are written once; a revision only gains
its decision (who approved or rejected it, when).

Revision ID: 0006
Revises: 0005
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def _created() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


def upgrade() -> None:
    op.create_table(
        "dataset_profiles",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("project_id", sa.Text(), nullable=False),
        sa.Column("dataset", sa.Text(), nullable=False),
        sa.Column("env", sa.Text(), nullable=False),
        sa.Column("fingerprint", sa.Text(), nullable=False),
        sa.Column("sampled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("profile", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=True),
        _created(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_dataset_profiles_lookup",
        "dataset_profiles",
        ["project_id", "dataset", "env", "created_at"],
    )
    op.create_table(
        "relationships",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("project_id", sa.Text(), nullable=False),
        sa.Column("from_dataset", sa.Text(), nullable=False),
        sa.Column("from_column", sa.Text(), nullable=False),
        sa.Column("to_dataset", sa.Text(), nullable=False),
        sa.Column("to_column", sa.Text(), nullable=False),
        sa.Column("cardinality", sa.Text(), nullable=False, server_default="many_to_one"),
        sa.Column("status", sa.Text(), nullable=False, server_default="suggested"),
        sa.Column("origin", sa.Text(), nullable=False, server_default="discovery"),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("evidence", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Text(), nullable=True),
        _created(),
        sa.Column("decided_by", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_relationships_project_id", "relationships", ["project_id"])
    op.create_index(
        "ux_relationships_pair",
        "relationships",
        ["project_id", "from_dataset", "from_column", "to_dataset", "to_column"],
        unique=True,
    )
    op.create_table(
        "semantic_objects",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("project_id", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("current_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("approved_revision", sa.Integer(), nullable=True),
        sa.Column("state", sa.Text(), nullable=False, server_default="active"),
        _created(),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ux_semantic_objects_name", "semantic_objects", ["project_id", "kind", "key"], unique=True
    )
    op.create_table(
        "semantic_revisions",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("object_id", sa.Text(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("origin", sa.Text(), nullable=False, server_default="user"),
        sa.Column("provider", sa.Text(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("author_id", sa.Text(), nullable=True),
        sa.Column("author_name", sa.Text(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("decided_by", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        _created(),
        sa.ForeignKeyConstraint(["object_id"], ["semantic_objects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ux_semantic_revisions_number", "semantic_revisions", ["object_id", "number"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ux_semantic_revisions_number", table_name="semantic_revisions")
    op.drop_table("semantic_revisions")
    op.drop_index("ux_semantic_objects_name", table_name="semantic_objects")
    op.drop_table("semantic_objects")
    op.drop_index("ux_relationships_pair", table_name="relationships")
    op.drop_index("ix_relationships_project_id", table_name="relationships")
    op.drop_table("relationships")
    op.drop_index("ix_dataset_profiles_lookup", table_name="dataset_profiles")
    op.drop_table("dataset_profiles")
