"""add agent lifecycle and sandbox support

Revision ID: f4a6b8c0d1e2
Revises: e3f5a7b9c1d2
Create Date: 2026-12-31 04:50:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f4a6b8c0d1e2"
down_revision: Union[str, Sequence[str], None] = "e3f5a7b9c1d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("agents", sa.Column("active_version_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_agents_active_version_id_agent_versions"),
        "agents",
        "agent_versions",
        ["active_version_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_table(
        "agent_lifecycle_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=True),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('published', 'activated', 'paused', 'disabled')",
            name=op.f("ck_agent_lifecycle_events_action"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_agent_lifecycle_events_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_agent_lifecycle_events_agent_id_agents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["agent_versions.id"],
            name=op.f("fk_agent_lifecycle_events_version_id_agent_versions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_agent_lifecycle_events_actor_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_lifecycle_events")),
    )
    op.create_index(
        "ix_agent_lifecycle_events_agent_id",
        "agent_lifecycle_events",
        ["agent_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_agent_lifecycle_events_agent_id",
        table_name="agent_lifecycle_events",
    )
    op.drop_table("agent_lifecycle_events")
    op.drop_constraint(
        "fk_agents_active_version_id_agent_versions",
        "agents",
        type_="foreignkey",
    )
    op.drop_column("agents", "active_version_id")
