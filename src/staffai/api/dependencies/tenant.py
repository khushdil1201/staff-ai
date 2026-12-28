from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from sqlalchemy import select

from staffai.api.dependencies.auth import CurrentUserId
from staffai.api.dependencies.database import SessionDep
from staffai.modules.identity.models import Membership, Organization, Role


@dataclass(frozen=True)
class TenantContext:
    organization_id: UUID
    user_id: UUID
    membership: Membership
    role_name: str


async def get_tenant_context(
    organization_id: UUID,
    session: SessionDep,
    current_user_id: CurrentUserId,
) -> TenantContext:
    organization = await session.get(Organization, organization_id)
    if organization is None or organization.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Organization unavailable."
        )

    membership = await session.scalar(
        select(Membership)
        .where(
            Membership.organization_id == organization_id,
            Membership.user_id == current_user_id,
            Membership.status == "active",
        )
        .limit(1)
    )
    if membership is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tenant access denied.")

    role = await session.get(Role, membership.role_id)
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Tenant role unavailable."
        )
    return TenantContext(
        organization_id=organization_id,
        user_id=current_user_id,
        membership=membership,
        role_name=role.name,
    )


TenantContextDep = Annotated[TenantContext, Depends(get_tenant_context)]
