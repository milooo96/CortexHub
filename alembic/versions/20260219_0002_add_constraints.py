"""Add production constraints and key expiry metadata

Revision ID: 20260219_0002
Revises: 20260219_0001
Create Date: 2026-02-19 04:10:00
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "20260219_0002"
down_revision = "20260219_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    op.add_column("api_keys", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))

    if dialect == "sqlite":
        op.create_index(
            "uq_projects_namespace_name",
            "projects",
            ["namespace_id", "name"],
            unique=True,
        )
        op.create_index(
            "uq_agents_namespace_name",
            "agents",
            ["namespace_id", "name"],
            unique=True,
        )
    else:
        op.create_unique_constraint("uq_projects_namespace_name", "projects", ["namespace_id", "name"])
        op.create_unique_constraint("uq_agents_namespace_name", "agents", ["namespace_id", "name"])

    op.create_index("ix_usage_events_event_type", "usage_events", ["event_type"], unique=False)
    if dialect == "postgresql":
        op.execute(
            "ALTER TABLE api_keys "
            "ADD CONSTRAINT ck_api_keys_scopes_non_empty "
            "CHECK (json_array_length(scopes) > 0)"
        )


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect == "postgresql":
        op.execute("ALTER TABLE api_keys DROP CONSTRAINT IF EXISTS ck_api_keys_scopes_non_empty")

    op.drop_index("ix_usage_events_event_type", table_name="usage_events")

    if dialect == "sqlite":
        op.drop_index("uq_agents_namespace_name", table_name="agents")
        op.drop_index("uq_projects_namespace_name", table_name="projects")
    else:
        op.drop_constraint("uq_agents_namespace_name", "agents", type_="unique")
        op.drop_constraint("uq_projects_namespace_name", "projects", type_="unique")

    op.drop_column("api_keys", "expires_at")
