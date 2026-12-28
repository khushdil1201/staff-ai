from collections.abc import Iterable

ROLE_PERMISSIONS = {
    "owner": {
        "organization.settings.manage",
        "organization.members.manage",
        "organization.members.invite",
        "branches.read",
        "branches.manage",
        "branches.assign_members",
    },
    "manager": {
        "organization.members.manage",
        "organization.members.invite",
        "branches.read",
        "branches.manage",
        "branches.assign_members",
    },
    "operator": {"branches.read"},
}


def role_has_permission(role_name: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role_name, set())


def filter_allowed_roles(role_names: Iterable[str]) -> set[str]:
    return {name for name in role_names if name in ROLE_PERMISSIONS}
