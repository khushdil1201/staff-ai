import asyncio
import uuid
from collections.abc import Awaitable, Callable
from typing import TypeAlias

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from staffai.api.dependencies.auth import get_current_user_id
from staffai.api.dependencies.database import get_db_session
from staffai.api.routes import organizations
from staffai.infrastructure.database.base import Base
from staffai.main import app
from staffai.modules.identity.models import Membership, Organization, Role, User
from staffai.modules.organizations.models import Branch, MemberBranch


OWNER_ROLE_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")
MANAGER_ROLE_ID = uuid.UUID("00000000-0000-4000-8000-000000000002")
OPERATOR_ROLE_ID = uuid.UUID("00000000-0000-4000-8000-000000000003")

Scenario: TypeAlias = Callable[
    [httpx.AsyncClient, async_sessionmaker[AsyncSession], dict[str, uuid.UUID]],
    Awaitable[None],
]


@pytest.fixture
def run_organization_test() -> Callable[[Scenario], None]:
    def run(scenario: Scenario) -> None:
        async def execute() -> None:
            engine = create_async_engine("sqlite+aiosqlite:///:memory:")
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            session_factory = async_sessionmaker(engine, expire_on_commit=False)

            async with session_factory() as session:
                session.add_all(
                    [
                        Role(id=OWNER_ROLE_ID, name="owner"),
                        Role(id=MANAGER_ROLE_ID, name="manager"),
                        Role(id=OPERATOR_ROLE_ID, name="operator"),
                    ]
                )
                await session.commit()

            async def override_session():
                async with session_factory() as session:
                    yield session

            current = {"id": uuid.uuid4()}

            async def override_current_user() -> uuid.UUID:
                return current["id"]

            app.dependency_overrides[get_db_session] = override_session
            app.dependency_overrides[get_current_user_id] = override_current_user
            try:
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    base_url="https://testserver",
                ) as client:
                    await scenario(client, session_factory, current)
            finally:
                app.dependency_overrides.pop(get_db_session, None)
                app.dependency_overrides.pop(get_current_user_id, None)
                await engine.dispose()

        asyncio.run(execute())

    return run


async def seed_organization(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[uuid.UUID, dict[str, uuid.UUID], dict[str, uuid.UUID]]:
    organization_id = uuid.uuid4()
    users = {
        "owner": uuid.uuid4(),
        "manager": uuid.uuid4(),
        "operator": uuid.uuid4(),
    }
    role_ids = {
        "owner": OWNER_ROLE_ID,
        "manager": MANAGER_ROLE_ID,
        "operator": OPERATOR_ROLE_ID,
    }
    async with session_factory() as session:
        organization = Organization(id=organization_id, name="Test Org")
        session.add(organization)
        for name, user_id in users.items():
            session.add(
                User(
                    id=user_id,
                    email=f"{name}@example.com",
                    password_hash="test-password-hash",
                    status="active",
                )
            )
            session.add(
                Membership(
                    organization_id=organization_id,
                    user_id=user_id,
                    role_id=role_ids[name],
                    status="active",
                )
            )
        await session.commit()
    return organization_id, users, role_ids


def test_owner_branch_crud_and_operator_denied(
    run_organization_test: Callable[[Scenario], None],
) -> None:
    async def scenario(
        client: httpx.AsyncClient,
        session_factory: async_sessionmaker[AsyncSession],
        current: dict[str, uuid.UUID],
    ) -> None:
        organization_id, users, _role_ids = await seed_organization(session_factory)
        current["id"] = users["owner"]

        created = await client.post(
            f"/api/v1/organizations/{organization_id}/branches",
            json={"name": "Main", "timezone": "UTC"},
        )
        assert created.status_code == 201

        current["id"] = users["operator"]
        denied = await client.post(
            f"/api/v1/organizations/{organization_id}/branches",
            json={"name": "Denied", "timezone": "UTC"},
        )
        assert denied.status_code == 403

        current["id"] = users["owner"]
        branch_id = created.json()["id"]
        updated = await client.patch(
            f"/api/v1/organizations/{organization_id}/branches/{branch_id}",
            json={"name": "Renamed"},
        )
        assert updated.status_code == 200
        assert updated.json()["name"] == "Renamed"

        async with session_factory() as session:
            other_organization = Organization(name="Other Org")
            session.add(other_organization)
            await session.flush()
            other_branch = Branch(
                organization_id=other_organization.id,
                name="Other Branch",
            )
            session.add(other_branch)
            await session.commit()
            other_branch_id = other_branch.id

        cross_organization_assignment = await client.post(
            f"/api/v1/organizations/{organization_id}/branches/{other_branch_id}"
            f"/members/{users['owner']}"
        )
        assert cross_organization_assignment.status_code == 404

    run_organization_test(scenario)


def test_manager_branch_list_is_limited_by_explicit_assignments(
    run_organization_test: Callable[[Scenario], None],
) -> None:
    async def scenario(
        client: httpx.AsyncClient,
        session_factory: async_sessionmaker[AsyncSession],
        current: dict[str, uuid.UUID],
    ) -> None:
        organization_id, users, _role_ids = await seed_organization(session_factory)
        async with session_factory() as session:
            allowed = Branch(organization_id=organization_id, name="Allowed")
            hidden = Branch(organization_id=organization_id, name="Hidden")
            session.add_all((allowed, hidden))
            await session.flush()
            session.add(
                MemberBranch(
                    organization_id=organization_id,
                    user_id=users["manager"],
                    branch_id=allowed.id,
                )
            )
            await session.commit()

        current["id"] = users["manager"]
        response = await client.get(f"/api/v1/organizations/{organization_id}/branches")

        assert response.status_code == 200
        assert [branch["name"] for branch in response.json()] == ["Allowed"]

    run_organization_test(scenario)


def test_owner_invitation_does_not_return_raw_token(
    run_organization_test: Callable[[Scenario], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    delivered: list[tuple[str, str, str]] = []

    async def capture_invitation(email: str, token: str, organization_name: str) -> None:
        delivered.append((email, token, organization_name))

    monkeypatch.setattr(organizations, "send_invitation_email", capture_invitation)

    async def scenario(
        client: httpx.AsyncClient,
        session_factory: async_sessionmaker[AsyncSession],
        current: dict[str, uuid.UUID],
    ) -> None:
        organization_id, users, _role_ids = await seed_organization(session_factory)
        current["id"] = users["owner"]

        response = await client.post(
            f"/api/v1/organizations/{organization_id}/invitations",
            json={"email": "invitee@example.com", "role": "operator"},
        )

        assert response.status_code == 202
        assert response.json() == {"status": "pending"}
        assert len(delivered) == 1
        assert delivered[0][0] == "invitee@example.com"
        assert delivered[0][1] not in response.text

    run_organization_test(scenario)


def test_user_cannot_enter_organization_without_membership(
    run_organization_test: Callable[[Scenario], None],
) -> None:
    async def scenario(
        client: httpx.AsyncClient,
        session_factory: async_sessionmaker[AsyncSession],
        current: dict[str, uuid.UUID],
    ) -> None:
        organization_id, users, _role_ids = await seed_organization(session_factory)
        async with session_factory() as session:
            other = Organization(name="Other Org")
            session.add(other)
            await session.commit()
            other_id = other.id

        current["id"] = users["owner"]
        response = await client.get(f"/api/v1/organizations/{other_id}/branches")
        assert response.status_code == 403

        async with session_factory() as session:
            organization = await session.get(Organization, organization_id)
            assert organization is not None
            organization.status = "suspended"
            await session.commit()

        suspended = await client.get(f"/api/v1/organizations/{organization_id}/branches")
        assert suspended.status_code == 403

    run_organization_test(scenario)
