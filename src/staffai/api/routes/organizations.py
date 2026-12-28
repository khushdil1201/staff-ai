from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from staffai.api.dependencies.auth import CurrentUserId
from staffai.api.dependencies.database import SessionDep
from staffai.api.dependencies.tenant import TenantContextDep
from staffai.modules.identity.email import EmailDeliveryError, send_invitation_email
from staffai.modules.identity.models import Membership, Organization, Role
from staffai.modules.identity.security import hash_token, new_one_time_token
from staffai.modules.organizations.models import Branch, Invitation, MemberBranch
from staffai.modules.organizations.rbac import role_has_permission
from staffai.modules.organizations.schemas import BranchCreate, BranchUpdate, InvitationCreate


router = APIRouter(prefix="/organizations", tags=["organizations"])


async def _membership(session: SessionDep, organization_id: UUID, user_id: UUID) -> Membership:
    membership = await session.scalar(
        select(Membership).where(
            Membership.organization_id == organization_id,
            Membership.user_id == user_id,
            Membership.status == "active",
        )
    )
    if membership is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    return membership


async def _role_name(session: SessionDep, membership: Membership) -> str:
    role = await session.get(Role, membership.role_id)
    return role.name if role else ""


async def _require_permission(
    session: SessionDep,
    organization_id: UUID,
    user_id: UUID,
    permission: str,
) -> tuple[Membership, str]:
    membership = await _membership(session, organization_id, user_id)
    role_name = await _role_name(session, membership)
    if not role_has_permission(role_name, permission):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied.")
    return membership, role_name


@router.post("/{organization_id}/branches", status_code=status.HTTP_201_CREATED)
async def create_branch(
    organization_id: UUID,
    payload: BranchCreate,
    session: SessionDep,
    tenant: TenantContextDep,
) -> dict[str, object]:
    await _require_permission(session, organization_id, tenant.user_id, "branches.manage")
    branch = Branch(
        organization_id=organization_id,
        name=payload.name,
        address=payload.address,
        timezone=payload.timezone,
    )
    session.add(branch)
    await session.commit()
    await session.refresh(branch)
    return {"id": str(branch.id), "name": branch.name, "status": branch.status}


@router.get("/{organization_id}/branches")
async def list_branches(
    organization_id: UUID,
    session: SessionDep,
    tenant: TenantContextDep,
) -> list[dict[str, object]]:
    _membership_row, role_name = await _require_permission(
        session, organization_id, tenant.user_id, "branches.read"
    )
    branches = list(
        (
            await session.scalars(
                select(Branch).where(
                    Branch.organization_id == organization_id,
                    Branch.status != "archived",
                )
            )
        )
    )
    if role_name == "owner":
        allowed = branches
    else:
        # Restrict manager/operator lists to explicit member_branches assignments.
        from staffai.modules.organizations.models import MemberBranch

        branch_ids = set(
            await session.scalars(
                select(MemberBranch.branch_id).where(
                    MemberBranch.organization_id == organization_id,
                    MemberBranch.user_id == tenant.user_id,
                )
            )
        )
        allowed = [branch for branch in branches if branch.id in branch_ids]
    return [
        {"id": str(branch.id), "name": branch.name, "status": branch.status} for branch in allowed
    ]


@router.patch("/{organization_id}/branches/{branch_id}")
async def update_branch(
    organization_id: UUID,
    branch_id: UUID,
    payload: BranchUpdate,
    session: SessionDep,
    tenant: TenantContextDep,
) -> dict[str, object]:
    await _require_permission(session, organization_id, tenant.user_id, "branches.manage")
    branch = await session.get(Branch, branch_id)
    if branch is None or branch.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found.")
    if payload.name is not None:
        branch.name = payload.name
    if payload.address is not None:
        branch.address = payload.address
    if payload.timezone is not None:
        branch.timezone = payload.timezone
    if payload.status is not None:
        if payload.status not in {"active", "suspended", "archived"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid status."
            )
        branch.status = payload.status
    await session.commit()
    await session.refresh(branch)
    return {"id": str(branch.id), "name": branch.name, "status": branch.status}


@router.post("/{organization_id}/branches/{branch_id}/members/{user_id}")
async def assign_branch_member(
    organization_id: UUID,
    branch_id: UUID,
    user_id: UUID,
    session: SessionDep,
    tenant: TenantContextDep,
) -> dict[str, str]:
    await _require_permission(
        session,
        organization_id,
        tenant.user_id,
        "branches.assign_members",
    )
    branch = await session.get(Branch, branch_id)
    membership = await session.scalar(
        select(Membership).where(
            Membership.organization_id == organization_id,
            Membership.user_id == user_id,
            Membership.status == "active",
        )
    )
    if branch is None or branch.organization_id != organization_id or membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Branch or member not found."
        )
    assignment = await session.get(MemberBranch, (organization_id, user_id, branch_id))
    if assignment is None:
        session.add(
            MemberBranch(
                organization_id=organization_id,
                user_id=user_id,
                branch_id=branch_id,
            )
        )
        await session.commit()
    return {"status": "assigned"}


@router.delete("/{organization_id}/branches/{branch_id}/members/{user_id}")
async def remove_branch_member(
    organization_id: UUID,
    branch_id: UUID,
    user_id: UUID,
    session: SessionDep,
    tenant: TenantContextDep,
) -> dict[str, str]:
    await _require_permission(
        session,
        organization_id,
        tenant.user_id,
        "branches.assign_members",
    )
    assignment = await session.get(MemberBranch, (organization_id, user_id, branch_id))
    if assignment is not None:
        await session.delete(assignment)
        await session.commit()
    return {"status": "removed"}


@router.post("/{organization_id}/invitations", status_code=status.HTTP_202_ACCEPTED)
async def create_invitation(
    organization_id: UUID,
    payload: InvitationCreate,
    session: SessionDep,
    tenant: TenantContextDep,
) -> dict[str, str]:
    inviter, _role_name = await _require_permission(
        session, organization_id, tenant.user_id, "organization.members.invite"
    )
    del inviter
    role = await session.scalar(select(Role).where(Role.name == payload.role))
    organization = await session.get(Organization, organization_id)
    if role is None or organization is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid invitation."
        )

    raw_token = new_one_time_token()
    invitation = Invitation(
        organization_id=organization_id,
        email=str(payload.email).lower(),
        role_id=role.id,
        invited_by_user_id=tenant.user_id,
        token_hash=hash_token(raw_token),
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    session.add(invitation)
    await session.commit()
    try:
        await send_invitation_email(invitation.email, raw_token, organization.name)
    except EmailDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Email delivery is temporarily unavailable.",
        ) from exc
    return {"status": "pending"}


@router.post("/invitations/{invitation_id}/cancel")
async def cancel_invitation(
    invitation_id: UUID,
    session: SessionDep,
    current_user_id: CurrentUserId,
) -> dict[str, str]:
    invitation = await session.get(Invitation, invitation_id)
    if invitation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found.")
    await _require_permission(
        session,
        invitation.organization_id,
        current_user_id,
        "organization.members.invite",
    )
    if invitation.status == "pending":
        invitation.status = "cancelled"
        await session.commit()
    return {"status": invitation.status}
