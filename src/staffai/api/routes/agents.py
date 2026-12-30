from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from staffai.api.dependencies.database import SessionDep
from staffai.api.dependencies.tenant import TenantContextDep
from staffai.modules.agents.models import (
    Agent,
    AgentConfiguration,
    AgentLifecycleEvent,
    AgentPermission,
    AgentVersion,
)
from staffai.modules.agents.schemas import (
    ActivatePayload,
    AgentCreate,
    AgentUpdate,
    PermissionsPayload,
    SandboxPayload,
)


router = APIRouter(prefix="/organizations/{organization_id}/agents", tags=["agents"])


def _require_agent_manager(tenant: TenantContextDep) -> None:
    if tenant.role_name not in {"owner", "manager"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied.")


def _agent_payload(agent: Agent, configuration: AgentConfiguration | None) -> dict[str, object]:
    return {
        "id": str(agent.id),
        "organization_id": str(agent.organization_id),
        "name": agent.name,
        "role": agent.role,
        "description": agent.description,
        "avatar_url": agent.avatar_url,
        "greeting": agent.greeting,
        "status": agent.status,
        "active_version_id": (
            str(agent.active_version_id) if agent.active_version_id is not None else None
        ),
        "configuration": (
            {
                "communication_style": configuration.communication_style,
                "instructions": configuration.instructions,
                "branch_ids": configuration.branch_ids,
                "knowledge_base_ids": configuration.knowledge_base_ids,
                "tool_names": configuration.tool_names,
                "limits": configuration.limits,
                "escalation": configuration.escalation,
            }
            if configuration
            else None
        ),
    }


@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_agent(
    organization_id: UUID,
    payload: AgentCreate,
    session: SessionDep,
    tenant: TenantContextDep,
) -> dict[str, object]:
    del organization_id
    _require_agent_manager(tenant)
    agent = Agent(
        organization_id=tenant.organization_id,
        name=payload.name,
        role=payload.role,
        description=payload.description,
        avatar_url=payload.avatar_url,
        greeting=payload.greeting,
        status="draft",
    )
    session.add(agent)
    await session.flush()
    configuration = AgentConfiguration(
        agent_id=agent.id,
        communication_style=payload.configuration.communication_style,
        instructions=payload.configuration.instructions,
        branch_ids=payload.configuration.branch_ids,
        knowledge_base_ids=payload.configuration.knowledge_base_ids,
        tool_names=payload.configuration.tool_names,
        limits=payload.configuration.limits,
        escalation=payload.configuration.escalation,
    )
    session.add(configuration)
    await session.commit()
    await session.refresh(agent)
    await session.refresh(configuration)
    return _agent_payload(agent, configuration)


@router.get("/")
async def list_agents(
    organization_id: UUID,
    session: SessionDep,
    tenant: TenantContextDep,
) -> list[dict[str, object]]:
    del organization_id
    _require_agent_manager(tenant)
    agents = list(
        await session.scalars(select(Agent).where(Agent.organization_id == tenant.organization_id))
    )
    result: list[dict[str, object]] = []
    for agent in agents:
        configuration = await session.scalar(
            select(AgentConfiguration).where(AgentConfiguration.agent_id == agent.id)
        )
        result.append(_agent_payload(agent, configuration))
    return result


@router.get("/{agent_id}")
async def get_agent(
    organization_id: UUID,
    agent_id: UUID,
    session: SessionDep,
    tenant: TenantContextDep,
) -> dict[str, object]:
    del organization_id
    _require_agent_manager(tenant)
    agent = await session.get(Agent, agent_id)
    if agent is None or agent.organization_id != tenant.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    configuration = await session.scalar(
        select(AgentConfiguration).where(AgentConfiguration.agent_id == agent.id)
    )
    return _agent_payload(agent, configuration)


@router.patch("/{agent_id}")
async def update_agent(
    organization_id: UUID,
    agent_id: UUID,
    payload: AgentUpdate,
    session: SessionDep,
    tenant: TenantContextDep,
) -> dict[str, object]:
    del organization_id
    _require_agent_manager(tenant)
    agent = await session.get(Agent, agent_id)
    if agent is None or agent.organization_id != tenant.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    for field in ("name", "role", "description", "avatar_url", "greeting"):
        value = getattr(payload, field)
        if value is not None:
            setattr(agent, field, value)

    if payload.configuration is not None:
        configuration = await session.scalar(
            select(AgentConfiguration).where(AgentConfiguration.agent_id == agent.id)
        )
        if configuration is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Configuration not found."
            )
        configuration.communication_style = payload.configuration.communication_style
        configuration.instructions = payload.configuration.instructions
        configuration.branch_ids = payload.configuration.branch_ids
        configuration.knowledge_base_ids = payload.configuration.knowledge_base_ids
        configuration.tool_names = payload.configuration.tool_names
        configuration.limits = payload.configuration.limits
        configuration.escalation = payload.configuration.escalation
    await session.commit()
    await session.refresh(agent)
    configuration = await session.scalar(
        select(AgentConfiguration).where(AgentConfiguration.agent_id == agent.id)
    )
    return _agent_payload(agent, configuration)


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(
    organization_id: UUID,
    agent_id: UUID,
    session: SessionDep,
    tenant: TenantContextDep,
) -> None:
    del organization_id
    _require_agent_manager(tenant)
    agent = await session.get(Agent, agent_id)
    if agent is None or agent.organization_id != tenant.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    configuration = await session.scalar(
        select(AgentConfiguration).where(AgentConfiguration.agent_id == agent.id)
    )
    if configuration is not None:
        await session.delete(configuration)
    await session.delete(agent)
    await session.commit()


@router.post("/{agent_id}/versions", status_code=status.HTTP_201_CREATED)
async def create_agent_version(
    organization_id: UUID,
    agent_id: UUID,
    session: SessionDep,
    tenant: TenantContextDep,
) -> dict[str, object]:
    del organization_id
    _require_agent_manager(tenant)
    agent = await session.get(Agent, agent_id)
    if agent is None or agent.organization_id != tenant.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    configuration = await session.scalar(
        select(AgentConfiguration).where(AgentConfiguration.agent_id == agent.id)
    )
    if configuration is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Configuration not found."
        )
    latest = await session.scalar(
        select(AgentVersion.version_number)
        .where(AgentVersion.agent_id == agent.id)
        .order_by(AgentVersion.version_number.desc())
        .limit(1)
    )
    version = AgentVersion(
        organization_id=tenant.organization_id,
        agent_id=agent.id,
        version_number=(latest or 0) + 1,
        snapshot={
            "agent": {
                "name": agent.name,
                "role": agent.role,
                "description": agent.description,
                "avatar_url": agent.avatar_url,
                "greeting": agent.greeting,
            },
            "configuration": {
                "communication_style": configuration.communication_style,
                "instructions": configuration.instructions,
                "branch_ids": list(configuration.branch_ids),
                "knowledge_base_ids": list(configuration.knowledge_base_ids),
                "tool_names": list(configuration.tool_names),
                "limits": dict(configuration.limits),
                "escalation": dict(configuration.escalation),
            },
        },
    )
    session.add(version)
    await session.commit()
    await session.refresh(version)
    return {
        "id": str(version.id),
        "agent_id": str(version.agent_id),
        "version_number": version.version_number,
        "snapshot": version.snapshot,
    }


@router.get("/{agent_id}/versions")
async def list_agent_versions(
    organization_id: UUID,
    agent_id: UUID,
    session: SessionDep,
    tenant: TenantContextDep,
) -> list[dict[str, object]]:
    del organization_id
    _require_agent_manager(tenant)
    agent = await session.get(Agent, agent_id)
    if agent is None or agent.organization_id != tenant.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    versions = list(
        await session.scalars(
            select(AgentVersion)
            .where(AgentVersion.agent_id == agent.id)
            .order_by(AgentVersion.version_number)
        )
    )
    return [
        {
            "id": str(version.id),
            "agent_id": str(version.agent_id),
            "version_number": version.version_number,
            "snapshot": version.snapshot,
        }
        for version in versions
    ]


@router.put("/{agent_id}/versions/{version_id}/permissions")
async def replace_agent_permissions(
    organization_id: UUID,
    agent_id: UUID,
    version_id: UUID,
    payload: PermissionsPayload,
    session: SessionDep,
    tenant: TenantContextDep,
) -> list[str]:
    del organization_id
    _require_agent_manager(tenant)
    agent = await session.get(Agent, agent_id)
    version = await session.get(AgentVersion, version_id)
    if (
        agent is None
        or agent.organization_id != tenant.organization_id
        or version is None
        or version.agent_id != agent.id
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Agent version not found."
        )
    existing = list(
        await session.scalars(
            select(AgentPermission).where(AgentPermission.agent_version_id == version.id)
        )
    )
    for permission in existing:
        await session.delete(permission)
    await session.flush()
    for tool_name in payload.tool_names:
        session.add(AgentPermission(agent_version_id=version.id, tool_name=tool_name))
    await session.commit()
    return payload.tool_names


@router.get("/{agent_id}/versions/{version_id}/permissions")
async def list_agent_permissions(
    organization_id: UUID,
    agent_id: UUID,
    version_id: UUID,
    session: SessionDep,
    tenant: TenantContextDep,
) -> list[str]:
    del organization_id
    _require_agent_manager(tenant)
    agent = await session.get(Agent, agent_id)
    version = await session.get(AgentVersion, version_id)
    if (
        agent is None
        or agent.organization_id != tenant.organization_id
        or version is None
        or version.agent_id != agent.id
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Agent version not found."
        )
    permissions = list(
        await session.scalars(
            select(AgentPermission.tool_name)
            .where(AgentPermission.agent_version_id == version.id)
            .order_by(AgentPermission.tool_name)
        )
    )
    return permissions


async def _record_lifecycle_event(
    session: SessionDep,
    tenant: TenantContextDep,
    agent: Agent,
    version_id: UUID | None,
    action: str,
) -> None:
    session.add(
        AgentLifecycleEvent(
            organization_id=tenant.organization_id,
            agent_id=agent.id,
            version_id=version_id,
            actor_user_id=tenant.user_id,
            action=action,
        )
    )


@router.post("/{agent_id}/activate")
async def activate_agent(
    organization_id: UUID,
    agent_id: UUID,
    payload: ActivatePayload,
    session: SessionDep,
    tenant: TenantContextDep,
) -> dict[str, object]:
    del organization_id
    _require_agent_manager(tenant)
    agent = await session.get(Agent, agent_id)
    if agent is None or agent.organization_id != tenant.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    try:
        version_id = UUID(payload.version_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Agent version not found."
        )
    version = await session.get(AgentVersion, version_id)
    if (
        version is None
        or version.organization_id != tenant.organization_id
        or version.agent_id != agent.id
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Agent version not found."
        )
    if agent.status not in {"draft", "paused", "disabled"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Agent cannot be activated from this state.",
        )
    previous_status = agent.status
    agent.status = "active"
    agent.active_version_id = version.id
    action = "published" if previous_status == "draft" else "activated"
    await _record_lifecycle_event(session, tenant, agent, version.id, action)
    await session.commit()
    await session.refresh(agent)
    configuration = await session.scalar(
        select(AgentConfiguration).where(AgentConfiguration.agent_id == agent.id)
    )
    return _agent_payload(agent, configuration)


@router.post("/{agent_id}/pause")
async def pause_agent(
    organization_id: UUID,
    agent_id: UUID,
    session: SessionDep,
    tenant: TenantContextDep,
) -> dict[str, object]:
    del organization_id
    _require_agent_manager(tenant)
    agent = await session.get(Agent, agent_id)
    if agent is None or agent.organization_id != tenant.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    if agent.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only an active agent can be paused.",
        )
    agent.status = "paused"
    await _record_lifecycle_event(session, tenant, agent, agent.active_version_id, "paused")
    await session.commit()
    await session.refresh(agent)
    configuration = await session.scalar(
        select(AgentConfiguration).where(AgentConfiguration.agent_id == agent.id)
    )
    return _agent_payload(agent, configuration)


@router.post("/{agent_id}/disable")
async def disable_agent(
    organization_id: UUID,
    agent_id: UUID,
    session: SessionDep,
    tenant: TenantContextDep,
) -> dict[str, object]:
    del organization_id
    _require_agent_manager(tenant)
    agent = await session.get(Agent, agent_id)
    if agent is None or agent.organization_id != tenant.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    if agent.status == "disabled":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Agent is already disabled.",
        )
    agent.status = "disabled"
    await _record_lifecycle_event(session, tenant, agent, agent.active_version_id, "disabled")
    await session.commit()
    await session.refresh(agent)
    configuration = await session.scalar(
        select(AgentConfiguration).where(AgentConfiguration.agent_id == agent.id)
    )
    return _agent_payload(agent, configuration)


@router.post("/{agent_id}/test")
async def test_agent_sandbox(
    organization_id: UUID,
    agent_id: UUID,
    payload: SandboxPayload,
    session: SessionDep,
    tenant: TenantContextDep,
) -> dict[str, object]:
    del organization_id
    _require_agent_manager(tenant)
    agent = await session.get(Agent, agent_id)
    if agent is None or agent.organization_id != tenant.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    if agent.status in {"paused", "disabled"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Agent sandbox is unavailable in this state.",
        )
    version = None
    if payload.version_id:
        try:
            version_id = UUID(payload.version_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Agent version not found.",
            )
        version = await session.get(AgentVersion, version_id)
        if (
            version is None
            or version.organization_id != tenant.organization_id
            or version.agent_id != agent.id
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Agent version not found.",
            )
    return {
        "mode": "sandbox",
        "message": "Sandbox response: no real tools or external systems were invoked.",
        "tool_calls": [],
        "side_effects": False,
    }


@router.get("/{agent_id}/lifecycle-events")
async def list_lifecycle_events(
    organization_id: UUID,
    agent_id: UUID,
    session: SessionDep,
    tenant: TenantContextDep,
) -> list[dict[str, object]]:
    del organization_id
    _require_agent_manager(tenant)
    agent = await session.get(Agent, agent_id)
    if agent is None or agent.organization_id != tenant.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    events = list(
        await session.scalars(
            select(AgentLifecycleEvent)
            .where(AgentLifecycleEvent.agent_id == agent.id)
            .order_by(AgentLifecycleEvent.created_at)
        )
    )
    return [
        {
            "id": str(event.id),
            "action": event.action,
            "version_id": str(event.version_id) if event.version_id else None,
            "actor_user_id": str(event.actor_user_id),
        }
        for event in events
    ]
