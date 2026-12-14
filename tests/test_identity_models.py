import uuid

from sqlalchemy import CheckConstraint, DateTime
from sqlalchemy.orm import configure_mappers
from sqlalchemy.types import Uuid

from staffai.infrastructure.database.base import Base
from staffai.modules.identity import Membership, Organization, User


def test_identity_models_register_on_shared_metadata() -> None:
    assert {"users", "organizations", "organization_members"} <= set(Base.metadata.tables)
    assert User.__table__ is Base.metadata.tables["users"]
    assert Organization.__table__ is Base.metadata.tables["organizations"]
    assert Membership.__table__ is Base.metadata.tables["organization_members"]


def test_user_uses_uuid_timestamps_and_case_insensitive_email_index() -> None:
    table = User.__table__
    email_index = next(index for index in table.indexes if index.name == "uq_users_email_ci")

    assert isinstance(table.c.id.type, Uuid)
    assert table.c.id.type.as_uuid
    assert isinstance(table.c.id.default.arg(None), uuid.UUID)
    assert table.c.email.type.length == 320
    assert table.c.password_hash.type.length == 255
    assert email_index.unique
    assert "lower(email)" in str(email_index.expressions[0])

    for column_name in ("created_at", "updated_at"):
        column = table.c[column_name]
        assert isinstance(column.type, DateTime)
        assert column.type.timezone
        assert column.server_default is not None
    assert table.c.updated_at.onupdate is not None


def test_organization_has_non_blank_fields_and_timezone_default() -> None:
    table = Organization.__table__
    checks = {
        constraint.name: str(constraint.sqltext)
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }

    assert checks["ck_organizations_name_not_blank"] == "length(trim(name)) > 0"
    assert checks["ck_organizations_timezone_not_blank"] == "length(trim(timezone)) > 0"
    assert checks["ck_organizations_status"] == "status IN ('active', 'suspended')"
    assert table.c.timezone.server_default is not None
    assert str(table.c.timezone.server_default.arg) == "'UTC'"


def test_membership_has_composite_key_cascading_foreign_keys_and_reverse_index() -> None:
    table = Membership.__table__
    primary_key = {column.name for column in table.primary_key.columns}
    foreign_keys = {
        foreign_key.parent.name: foreign_key.ondelete for foreign_key in table.foreign_keys
    }
    check_constraints = {
        constraint.name: str(constraint.sqltext)
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }

    assert primary_key == {"organization_id", "user_id"}
    assert foreign_keys == {"organization_id": "CASCADE", "user_id": "CASCADE"}
    assert check_constraints == {
        "ck_organization_members_role": "role IN ('owner', 'manager', 'operator')",
        "ck_organization_members_status": "status IN ('active', 'suspended')",
    }
    assert any(
        index.name == "ix_organization_members_user_id"
        and [column.name for column in index.columns] == ["user_id"]
        for index in table.indexes
    )


def test_membership_relationships_configure_bidirectionally() -> None:
    configure_mappers()

    assert Membership.organization.property.back_populates == "memberships"
    assert Membership.user.property.back_populates == "memberships"
    assert Organization.memberships.property.back_populates == "organization"
    assert User.memberships.property.back_populates == "user"
