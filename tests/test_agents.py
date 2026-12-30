import asyncio
import uuid
from collections.abc import Awaitable, Callable
from typing import TypeAlias

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from staffai.api.dependencies.auth import get_current_user_id
from staffai.api.dependencies.database import get_db_session
from staffai.infrastructure.database.base import Base
from staffai.main import app
from staffai.modules.agents.models import Agent, AgentConfiguration
from staffai.modules.identity.models import Membership, Organization, Role, User


OWNER_ROLE_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")
MANAGER_ROLE_ID = uuid.UUID("00000000-0000-4000-8000-000000000002")
OPERATOR_ROLE_ID = uuid.UUID("00000000-0000-4000-8000-000000000003")

Scenario: TypeAlias = Callable[
    [httpx.AsyncClient, async_sessionmaker[AsyncSession], dict[str, uuid.UUID]],
    Awaitable[None],
]


@pytest.fixture
def run_agent_test() -> Callable[[Scenario], None]:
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


async def seed_tenant(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[uuid.UUID, dict[str, uuid.UUID]]:
    organization_id = uuid.uuid4()
    users = {"owner": uuid.uuid4(), "operator": uuid.uuid4()}
    async with session_factory() as session:
        session.add(Organization(id=organization_id, name="Agent Org"))
        for name, user_id in users.items():
            session.add(
                User(
                    id=user_id,
                    email=f"{name}@agents.test",
                    password_hash="test-password-hash",
                    status="active",
                )
            )
            session.add(
                Membership(
                    organization_id=organization_id,
                    user_id=user_id,
                    role_id=OWNER_ROLE_ID if name == "owner" else OPERATOR_ROLE_ID,
                    status="active",
                )
            )
        await session.commit()
    return organization_id, users


def agent_payload() -> dict[str, object]:
    return {
        "name": "Reception",
        "role": "Administrator",
        "description": "Handles requests",
        "greeting": "Hello",
        "configuration": {
            "communication_style": "friendly",
            "instructions": "Be concise",
            "branch_ids": [],
            "knowledge_base_ids": [],
            "tool_names": [],
            "limits": {"max_steps": 10},
            "escalation": {"enabled": True},
        },
    }


def test_agent_create_get_update_and_delete(
    run_agent_test: Callable[[Scenario], None],
) -> None:
    async def scenario(
        client: httpx.AsyncClient,
        session_factory: async_sessionmaker[AsyncSession],
        current: dict[str, uuid.UUID],
    ) -> None:
        organization_id, users = await seed_tenant(session_factory)
        current["id"] = users["owner"]

        created = await client.post(
            f"/api/v1/organizations/{organization_id}/agents/",
            json=agent_payload(),
        )
        assert created.status_code == 201
        agent_id = created.json()["id"]
        assert created.json()["status"] == "draft"
        assert created.json()["configuration"]["limits"] == {"max_steps": 10}

        fetched = await client.get(f"/api/v1/organizations/{organization_id}/agents/{agent_id}")
        assert fetched.status_code == 200

        updated_payload = agent_payload()
        updated_payload["name"] = "Front Desk"
        updated_payload["configuration"]["instructions"] = "Answer briefly"
        updated = await client.patch(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}",
            json={"name": "Front Desk", "configuration": updated_payload["configuration"]},
        )
        assert updated.status_code == 200
        assert updated.json()["name"] == "Front Desk"
        assert updated.json()["configuration"]["instructions"] == "Answer briefly"

        deleted = await client.delete(f"/api/v1/organizations/{organization_id}/agents/{agent_id}")
        assert deleted.status_code == 204
        async with session_factory() as session:
            assert await session.get(Agent, uuid.UUID(agent_id)) is None
            assert (
                await session.scalar(
                    select(AgentConfiguration).where(
                        AgentConfiguration.agent_id == uuid.UUID(agent_id)
                    )
                )
                is None
            )

    run_agent_test(scenario)


def test_agent_tenant_and_role_boundaries(
    run_agent_test: Callable[[Scenario], None],
) -> None:
    async def scenario(
        client: httpx.AsyncClient,
        session_factory: async_sessionmaker[AsyncSession],
        current: dict[str, uuid.UUID],
    ) -> None:
        organization_id, users = await seed_tenant(session_factory)
        current["id"] = users["operator"]
        denied = await client.post(
            f"/api/v1/organizations/{organization_id}/agents/",
            json=agent_payload(),
        )
        assert denied.status_code == 403

        other_organization_id = uuid.uuid4()
        async with session_factory() as session:
            session.add(Organization(id=other_organization_id, name="Other"))
            await session.commit()

        current["id"] = users["owner"]
        cross_tenant = await client.get(f"/api/v1/organizations/{other_organization_id}/agents/")
        assert cross_tenant.status_code == 403

    run_agent_test(scenario)


def test_agent_version_is_snapshot_and_permissions_replace(
    run_agent_test: Callable[[Scenario], None],
) -> None:
    async def scenario(
        client: httpx.AsyncClient,
        session_factory: async_sessionmaker[AsyncSession],
        current: dict[str, uuid.UUID],
    ) -> None:
        organization_id, users = await seed_tenant(session_factory)
        current["id"] = users["owner"]
        created = await client.post(
            f"/api/v1/organizations/{organization_id}/agents/",
            json=agent_payload(),
        )
        agent_id = created.json()["id"]
        version_response = await client.post(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}/versions"
        )
        assert version_response.status_code == 201
        version_id = version_response.json()["id"]
        snapshot = version_response.json()["snapshot"]

        permissions = await client.put(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}"
            f"/versions/{version_id}/permissions",
            json={"tool_names": ["search_knowledge", "get_branches"]},
        )
        assert permissions.status_code == 200
        assert permissions.json() == ["search_knowledge", "get_branches"]

        replaced = await client.put(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}"
            f"/versions/{version_id}/permissions",
            json={"tool_names": ["get_services"]},
        )
        assert replaced.status_code == 200
        listed = await client.get(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}"
            f"/versions/{version_id}/permissions"
        )
        assert listed.json() == ["get_services"]

        patch = await client.patch(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}",
            json={
                "name": "Changed",
                "configuration": {
                    "communication_style": "formal",
                    "instructions": "Changed",
                },
            },
        )
        assert patch.status_code == 200
        snapshot_after = await client.get(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}/versions"
        )
        assert snapshot_after.status_code == 200
        assert snapshot_after.json()[0]["snapshot"] == snapshot

    run_agent_test(scenario)


def test_agent_permissions_reject_unknown_tools(
    run_agent_test: Callable[[Scenario], None],
) -> None:
    async def scenario(
        client: httpx.AsyncClient,
        session_factory: async_sessionmaker[AsyncSession],
        current: dict[str, uuid.UUID],
    ) -> None:
        organization_id, users = await seed_tenant(session_factory)
        current["id"] = users["owner"]
        created = await client.post(
            f"/api/v1/organizations/{organization_id}/agents/",
            json=agent_payload(),
        )
        agent_id = created.json()["id"]
        version = await client.post(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}/versions"
        )
        version_id = version.json()["id"]
        denied = await client.put(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}"
            f"/versions/{version_id}/permissions",
            json={"tool_names": ["unknown_tool"]},
        )
        assert denied.status_code == 422

    run_agent_test(scenario)


def test_agent_lifecycle_publish_pause_activate_disable_and_sandbox(
    run_agent_test: Callable[[Scenario], None],
) -> None:
    async def scenario(
        client: httpx.AsyncClient,
        session_factory: async_sessionmaker[AsyncSession],
        current: dict[str, uuid.UUID],
    ) -> None:
        organization_id, users = await seed_tenant(session_factory)
        current["id"] = users["owner"]
        created = await client.post(
            f"/api/v1/organizations/{organization_id}/agents/",
            json=agent_payload(),
        )
        agent_id = created.json()["id"]

        cross_tenant = await client.post(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}/activate",
            json={"version_id": str(uuid.uuid4())},
        )
        assert cross_tenant.status_code == 404

        version = await client.post(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}/versions"
        )
        assert version.status_code == 201
        version_id = version.json()["id"]

        published = await client.post(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}/activate",
            json={"version_id": version_id},
        )
        assert published.status_code == 200
        assert published.json()["status"] == "active"
        assert published.json()["active_version_id"] == version_id

        sandbox = await client.post(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}/test",
            json={"message": "Hello", "version_id": version_id},
        )
        assert sandbox.status_code == 200
        assert sandbox.json() == {
            "mode": "sandbox",
            "message": "Sandbox response: no real tools or external systems were invoked.",
            "tool_calls": [],
            "side_effects": False,
        }

        paused = await client.post(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}/pause"
        )
        assert paused.status_code == 200
        assert paused.json()["status"] == "paused"

        paused_sandbox = await client.post(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}/test",
            json={"message": "Hello"},
        )
        assert paused_sandbox.status_code == 409

        reactivated = await client.post(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}/activate",
            json={"version_id": version_id},
        )
        assert reactivated.status_code == 200
        assert reactivated.json()["status"] == "active"

        disabled = await client.post(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}/disable"
        )
        assert disabled.status_code == 200
        assert disabled.json()["status"] == "disabled"
        assert disabled.json()["active_version_id"] == version_id

        events = await client.get(
            f"/api/v1/organizations/{organization_id}/agents/{agent_id}/lifecycle-events"
        )
        assert events.status_code == 200
        assert [event["action"] for event in events.json()] == [
            "published",
            "paused",
            "activated",
            "disabled",
        ]

    run_agent_test(scenario)
