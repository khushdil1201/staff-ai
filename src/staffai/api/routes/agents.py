from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from staffai.api.dependencies.database import SessionDep
from staffai.api.dependencies.tenant import TenantContextDep
from staffai.modules.agents.models import Agent, AgentConfiguration
from staffai.modules.agents.schemas import AgentCreate, AgentUpdate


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
