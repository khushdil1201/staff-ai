from staffai.modules.organizations.rbac import ROLE_PERMISSIONS, role_has_permission


def test_seeded_role_permission_matrix() -> None:
    assert ROLE_PERMISSIONS["owner"] == {
        "organization.settings.manage",
        "organization.members.manage",
        "organization.members.invite",
        "branches.read",
        "branches.manage",
        "branches.assign_members",
    }
    assert ROLE_PERMISSIONS["manager"] == {
        "organization.members.manage",
        "organization.members.invite",
        "branches.read",
        "branches.manage",
        "branches.assign_members",
    }
    assert ROLE_PERMISSIONS["operator"] == {"branches.read"}


def test_rbac_denies_unknown_role_and_unauthorized_permission() -> None:
    assert not role_has_permission("operator", "branches.manage")
    assert not role_has_permission("unknown", "branches.read")
    assert role_has_permission("owner", "organization.settings.manage")
