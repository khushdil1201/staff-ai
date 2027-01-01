"""add RBAC, invitations, and branches

Revision ID: c7f1a2b3d4e5
Revises: ab41d207e6c9
Create Date: 2026-12-19 04:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c7f1a2b3d4e5"
down_revision: Union[str, Sequence[str], None] = "ab41d207e6c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OWNER_ID = "00000000-0000-4000-8000-000000000001"
MANAGER_ID = "00000000-0000-4000-8000-000000000002"
OPERATOR_ID = "00000000-0000-4000-8000-000000000003"

PERMISSIONS = {
    "organization.settings.manage": "10000000-0000-4000-8000-000000000001",
    "organization.members.manage": "10000000-0000-4000-8000-000000000002",
    "organization.members.invite": "10000000-0000-4000-8000-000000000003",
    "branches.read": "10000000-0000-4000-8000-000000000004",
    "branches.manage": "10000000-0000-4000-8000-000000000005",
    "branches.assign_members": "10000000-0000-4000-8000-000000000006",
}


def upgrade() -> None:
    op.create_table(
        "roles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_roles")),
        sa.UniqueConstraint("name", name=op.f("uq_roles_name")),
    )
    op.create_table(
        "permissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=128), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_permissions")),
        sa.UniqueConstraint("code", name=op.f("uq_permissions_code")),
    )
    op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("permission_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["permission_id"],
            ["permissions.id"],
            name=op.f("fk_role_permissions_permission_id_permissions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["roles.id"],
            name=op.f("fk_role_permissions_role_id_roles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("role_id", "permission_id", name=op.f("pk_role_permissions")),
    )
    op.create_index(
        "ix_role_permissions_permission_id",
        "role_permissions",
        ["permission_id"],
        unique=False,
    )

    roles = sa.table(
        "roles",
        sa.column("id", sa.Uuid()),
        sa.column("name", sa.String()),
        sa.column("description", sa.String()),
    )
    permissions = sa.table(
        "permissions",
        sa.column("id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("description", sa.String()),
    )
    role_permissions = sa.table(
        "role_permissions",
        sa.column("role_id", sa.Uuid()),
        sa.column("permission_id", sa.Uuid()),
    )
    op.bulk_insert(
        roles,
        [
            {"id": OWNER_ID, "name": "owner", "description": "Organization owner"},
            {"id": MANAGER_ID, "name": "manager", "description": "Organization manager"},
            {"id": OPERATOR_ID, "name": "operator", "description": "Organization operator"},
        ],
    )
    op.bulk_insert(
        permissions,
        [
            {"id": permission_id, "code": code, "description": code}
            for code, permission_id in PERMISSIONS.items()
        ],
    )
    owner_permissions = list(PERMISSIONS.values())
    manager_permissions = [
        PERMISSIONS["organization.members.manage"],
        PERMISSIONS["organization.members.invite"],
        PERMISSIONS["branches.read"],
        PERMISSIONS["branches.manage"],
        PERMISSIONS["branches.assign_members"],
    ]
    operator_permissions = [PERMISSIONS["branches.read"]]
    op.bulk_insert(
        role_permissions,
        [
            {"role_id": OWNER_ID, "permission_id": permission_id}
            for permission_id in owner_permissions
        ]
        + [
            {"role_id": MANAGER_ID, "permission_id": permission_id}
            for permission_id in manager_permissions
        ]
        + [
            {"role_id": OPERATOR_ID, "permission_id": permission_id}
            for permission_id in operator_permissions
        ],
    )

    op.add_column("organization_members", sa.Column("role_id", sa.Uuid(), nullable=True))
    op.execute(
        sa.text(
            "UPDATE organization_members SET role_id = "
            "CASE role "
            "WHEN 'owner' THEN '00000000-0000-4000-8000-000000000001'::uuid "
            "WHEN 'manager' THEN '00000000-0000-4000-8000-000000000002'::uuid "
            "ELSE '00000000-0000-4000-8000-000000000003'::uuid END"
        )
    )
    op.alter_column("organization_members", "role_id", existing_type=sa.Uuid(), nullable=False)
    op.execute("ALTER TABLE organization_members DROP CONSTRAINT ck_organization_members_role")
    op.drop_column("organization_members", "role")
    op.create_foreign_key(
        op.f("fk_organization_members_role_id_roles"),
        "organization_members",
        "roles",
        ["role_id"],
        ["id"],
    )

    op.create_table(
        "branches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("address", sa.String(length=512), nullable=True),
        sa.Column(
            "timezone", sa.String(length=64), server_default=sa.text("'UTC'"), nullable=False
        ),
        sa.Column(
            "status", sa.String(length=16), server_default=sa.text("'active'"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_branches_name_not_blank")),
        sa.CheckConstraint(
            "status IN ('active', 'suspended', 'archived')",
            name=op.f("ck_branches_status"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_branches_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_branches")),
        sa.UniqueConstraint(
            "id",
            "organization_id",
            name=op.f("uq_branches_id_organization_id"),
        ),
    )
    op.create_index("ix_branches_organization_id", "branches", ["organization_id"], unique=False)

    op.create_table(
        "member_branches",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branches.id"],
            name=op.f("fk_member_branches_branch_id_branches"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "branch_id"],
            ["branches.organization_id", "branches.id"],
            name=op.f("fk_member_branches_branch_organization"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["organization_members.organization_id", "organization_members.user_id"],
            name=op.f("fk_member_branches_membership"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "organization_id",
            "user_id",
            "branch_id",
            name=op.f("pk_member_branches"),
        ),
    )
    op.create_index("ix_member_branches_branch_id", "member_branches", ["branch_id"], unique=False)

    op.create_table(
        "invitations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("invited_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "status", sa.String(length=16), server_default=sa.text("'pending'"), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'accepted', 'expired', 'cancelled')",
            name=op.f("ck_invitations_status"),
        ),
        sa.ForeignKeyConstraint(
            ["invited_by_user_id"],
            ["users.id"],
            name=op.f("fk_invitations_invited_by_user_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_invitations_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["roles.id"],
            name=op.f("fk_invitations_role_id_roles"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invitations")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_invitations_token_hash")),
    )
    op.create_index(
        "ix_invitations_organization_id", "invitations", ["organization_id"], unique=False
    )
    op.create_index("ix_invitations_email", "invitations", ["email"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_invitations_email", table_name="invitations")
    op.drop_index("ix_invitations_organization_id", table_name="invitations")
    op.drop_table("invitations")
    op.drop_index("ix_member_branches_branch_id", table_name="member_branches")
    op.drop_table("member_branches")
    op.drop_index("ix_branches_organization_id", table_name="branches")
    op.drop_table("branches")
    op.drop_constraint(
        "fk_organization_members_role_id_roles",
        "organization_members",
        type_="foreignkey",
    )
    op.add_column(
        "organization_members",
        sa.Column("role", sa.String(length=16), nullable=True),
    )
    op.execute(
        sa.text(
            "UPDATE organization_members SET role = "
            "(SELECT name FROM roles WHERE roles.id = organization_members.role_id)"
        )
    )
    op.alter_column(
        "organization_members", "role", existing_type=sa.String(length=16), nullable=False
    )
    op.create_check_constraint(
        "role",
        "organization_members",
        "role IN ('owner', 'manager', 'operator')",
    )
    op.drop_column("organization_members", "role_id")
    op.drop_index("ix_role_permissions_permission_id", table_name="role_permissions")
    op.drop_table("role_permissions")
    op.drop_table("permissions")
    op.drop_table("roles")
