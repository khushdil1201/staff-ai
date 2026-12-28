import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Cookie, Header, HTTPException, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from staffai.api.dependencies.database import SessionDep
from staffai.core.config import get_settings
from staffai.modules.identity.email import (
    EmailDeliveryError,
    send_password_reset_email,
    send_verification_email,
)
from staffai.modules.identity.models import (
    EmailVerification,
    Membership,
    Organization,
    PasswordReset,
    RefreshSession,
    Role,
    User,
)
from staffai.modules.organizations.models import Invitation
from staffai.modules.identity.schemas import (
    AcceptedResponse,
    EmailRequest,
    LoginRequest,
    PasswordResetRequest,
    RegisterRequest,
    TokenResponse,
    VerifiedResponse,
    VerifyEmailRequest,
)
from staffai.modules.identity.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password_async,
    hash_token,
    new_csrf_token,
    new_one_time_token,
    verify_password_async,
)


router = APIRouter(prefix="/auth", tags=["auth"])
REFRESH_COOKIE = "staffai_refresh"
CSRF_COOKIE = "staffai_csrf"
CSRF_HEADER = "X-CSRF-Token"
INVALID_CREDENTIALS = "Invalid email or password."
INVALID_TOKEN = "Invalid or expired token."
ACCEPTED_MESSAGE = "If the account can be processed, instructions will be sent."


def _now() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _set_auth_cookies(response: Response, refresh_token: str, csrf_token: str) -> None:
    settings = get_settings()
    max_age = settings.REFRESH_TOKEN_TTL_DAYS * 86400
    cookie_path = f"{settings.API_V1_PREFIX}/auth"
    response.set_cookie(
        REFRESH_COOKIE,
        refresh_token,
        max_age=max_age,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="lax",
        path=cookie_path,
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token,
        max_age=max_age,
        httponly=False,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="lax",
        path=cookie_path,
    )


def _clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    cookie_path = f"{settings.API_V1_PREFIX}/auth"
    for name, httponly in ((REFRESH_COOKIE, True), (CSRF_COOKIE, False)):
        response.delete_cookie(
            name,
            path=cookie_path,
            secure=settings.AUTH_COOKIE_SECURE,
            httponly=httponly,
            samesite="lax",
        )


def _claim_uuid(claims: dict[str, object], key: str) -> uuid.UUID | None:
    value = claims.get(key)
    if not isinstance(value, str):
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def _email_conflict(error: IntegrityError) -> bool:
    original = error.orig
    diagnostic = getattr(original, "diag", None)
    constraint_name = getattr(diagnostic, "constraint_name", None) or getattr(
        original, "constraint_name", None
    )
    return constraint_name == "uq_users_email_ci" or "uq_users_email_ci" in str(original)


async def _deliver_verification(email: str, token: str) -> None:
    try:
        await send_verification_email(email, token)
    except EmailDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Email delivery is temporarily unavailable.",
        ) from exc


def _check_csrf(cookie_value: str | None, header_value: str | None) -> None:
    if (
        not cookie_value
        or not header_value
        or not secrets.compare_digest(cookie_value, header_value)
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed.")


@router.post("/register", status_code=status.HTTP_202_ACCEPTED, response_model=AcceptedResponse)
async def register(payload: RegisterRequest, session: SessionDep) -> AcceptedResponse:
    existing_user_id = await session.scalar(
        select(User.id).where(func.lower(User.email) == payload.email)
    )
    if existing_user_id is not None:
        return AcceptedResponse(message=ACCEPTED_MESSAGE)

    user = User(
        id=uuid.uuid4(),
        email=payload.email,
        password_hash=await hash_password_async(payload.password),
        status="pending",
    )
    organization = Organization(
        id=uuid.uuid4(),
        name=payload.organization_name,
        timezone=payload.timezone,
    )
    owner_role = await session.scalar(select(Role).where(Role.name == "owner"))
    if owner_role is None:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authorization configuration is unavailable.",
        )
    membership = Membership(
        organization_id=organization.id,
        user_id=user.id,
        role_id=owner_role.id,
        status="active",
    )
    verification_token = new_one_time_token()
    verification = EmailVerification(
        user_id=user.id,
        token_hash=hash_token(verification_token),
        expires_at=_now() + timedelta(hours=get_settings().EMAIL_VERIFICATION_TOKEN_TTL_HOURS),
    )
    session.add_all((user, organization, membership, verification))
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        if _email_conflict(exc):
            return AcceptedResponse(message=ACCEPTED_MESSAGE)
        raise

    await _deliver_verification(user.email, verification_token)
    return AcceptedResponse(message=ACCEPTED_MESSAGE)


@router.post("/verify-email", response_model=VerifiedResponse)
async def verify_email(payload: VerifyEmailRequest, session: SessionDep) -> VerifiedResponse:
    verification = await session.scalar(
        select(EmailVerification).where(
            EmailVerification.token_hash == hash_token(payload.token),
            EmailVerification.consumed_at.is_(None),
        )
    )
    if verification is None or _as_utc(verification.expires_at) <= _now():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=INVALID_TOKEN)

    consumed = await session.execute(
        update(EmailVerification)
        .where(
            EmailVerification.id == verification.id,
            EmailVerification.consumed_at.is_(None),
        )
        .values(consumed_at=_now())
    )
    if consumed.rowcount != 1:
        await session.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=INVALID_TOKEN)

    user = await session.get(User, verification.user_id)
    if user is None or user.status != "pending":
        await session.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=INVALID_TOKEN)
    user.status = "active"
    await session.commit()
    return VerifiedResponse()


@router.post(
    "/verification/resend",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AcceptedResponse,
)
async def resend_verification(payload: EmailRequest, session: SessionDep) -> AcceptedResponse:
    user = await session.scalar(select(User).where(func.lower(User.email) == payload.email))
    if user is None or user.status != "pending":
        return AcceptedResponse(message=ACCEPTED_MESSAGE)

    verification_token = new_one_time_token()
    await session.execute(
        update(EmailVerification)
        .where(
            EmailVerification.user_id == user.id,
            EmailVerification.consumed_at.is_(None),
        )
        .values(consumed_at=_now())
    )
    session.add(
        EmailVerification(
            user_id=user.id,
            token_hash=hash_token(verification_token),
            expires_at=_now() + timedelta(hours=get_settings().EMAIL_VERIFICATION_TOKEN_TTL_HOURS),
        )
    )
    await session.commit()
    await _deliver_verification(user.email, verification_token)
    return AcceptedResponse(message=ACCEPTED_MESSAGE)


@router.post(
    "/password/forgot",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AcceptedResponse,
)
async def forgot_password(payload: EmailRequest, session: SessionDep) -> AcceptedResponse:
    user = await session.scalar(select(User).where(func.lower(User.email) == payload.email))
    if user is None or user.status != "active":
        return AcceptedResponse(message=ACCEPTED_MESSAGE)

    reset_token = new_one_time_token()
    now = _now()
    await session.execute(
        update(PasswordReset)
        .where(
            PasswordReset.user_id == user.id,
            PasswordReset.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )
    session.add(
        PasswordReset(
            user_id=user.id,
            token_hash=hash_token(reset_token),
            expires_at=now + timedelta(hours=get_settings().PASSWORD_RESET_TOKEN_TTL_HOURS),
        )
    )
    await session.commit()
    try:
        await send_password_reset_email(user.email, reset_token)
    except EmailDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Email delivery is temporarily unavailable.",
        ) from exc
    return AcceptedResponse(message=ACCEPTED_MESSAGE)


@router.post("/password/reset", response_model=VerifiedResponse)
async def reset_password(
    payload: PasswordResetRequest,
    response: Response,
    session: SessionDep,
) -> VerifiedResponse:
    reset = await session.scalar(
        select(PasswordReset).where(
            PasswordReset.token_hash == hash_token(payload.token),
            PasswordReset.consumed_at.is_(None),
        )
    )
    if reset is None or _as_utc(reset.expires_at) <= _now():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=INVALID_TOKEN)

    user = await session.get(User, reset.user_id)
    if user is None or user.status != "active":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=INVALID_TOKEN)

    now = _now()
    consumed = await session.execute(
        update(PasswordReset)
        .where(
            PasswordReset.id == reset.id,
            PasswordReset.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )
    if consumed.rowcount != 1:
        await session.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=INVALID_TOKEN)

    user.password_hash = await hash_password_async(payload.new_password)
    await session.execute(
        update(PasswordReset)
        .where(
            PasswordReset.user_id == user.id,
            PasswordReset.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )
    await session.execute(
        update(RefreshSession)
        .where(
            RefreshSession.user_id == user.id,
            RefreshSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    await session.commit()
    _clear_auth_cookies(response)
    return VerifiedResponse(message="Password reset.")


@router.post("/invitations/{token}/accept")
async def accept_invitation(token: str, session: SessionDep) -> dict[str, str]:
    invitation = await session.scalar(
        select(Invitation).where(
            Invitation.token_hash == hash_token(token),
            Invitation.status == "pending",
        )
    )
    if invitation is None or _as_utc(invitation.expires_at) <= _now():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=INVALID_TOKEN)
    user = await session.scalar(select(User).where(func.lower(User.email) == invitation.email))
    if user is None or user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invitation requires an active account.",
        )
    existing = await session.scalar(
        select(Membership).where(
            Membership.organization_id == invitation.organization_id,
            Membership.user_id == user.id,
        )
    )
    if existing is None:
        session.add(
            Membership(
                organization_id=invitation.organization_id,
                user_id=user.id,
                role_id=invitation.role_id,
                status="active",
            )
        )
    invitation.status = "accepted"
    invitation.accepted_at = _now()
    await session.commit()
    return {"status": "accepted"}


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    response: Response,
    session: SessionDep,
) -> TokenResponse:
    user = await session.scalar(select(User).where(func.lower(User.email) == payload.email))
    if not await verify_password_async(payload.password, user.password_hash if user else None):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INVALID_CREDENTIALS)
    if user is None or user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is not available for authentication.",
        )

    settings = get_settings()
    session_id = uuid.uuid4()
    family_id = uuid.uuid4()
    refresh_token = create_refresh_token(user.id, session_id)
    csrf_token = new_csrf_token()
    auth_session = RefreshSession(
        id=session_id,
        user_id=user.id,
        family_id=family_id,
        token_hash=hash_token(refresh_token),
        csrf_token_hash=hash_token(csrf_token),
        expires_at=_now() + timedelta(days=settings.REFRESH_TOKEN_TTL_DAYS),
    )
    session.add(auth_session)
    await session.commit()
    _set_auth_cookies(response, refresh_token, csrf_token)
    return TokenResponse(access_token=create_access_token(user.id), csrf_token=csrf_token)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    response: Response,
    session: SessionDep,
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
    csrf_cookie: str | None = Cookie(default=None, alias=CSRF_COOKIE),
    csrf_header: str | None = Header(default=None, alias=CSRF_HEADER),
) -> TokenResponse:
    _check_csrf(csrf_cookie, csrf_header)
    if not refresh_cookie:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INVALID_TOKEN)

    claims = decode_token(refresh_cookie, "refresh")
    session_id = _claim_uuid(claims, "sid") if claims else None
    user_id = _claim_uuid(claims, "sub") if claims else None
    if session_id is None or user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INVALID_TOKEN)

    auth_session = await session.get(RefreshSession, session_id)
    if auth_session is None or auth_session.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INVALID_TOKEN)
    now = _now()
    old_token_hash = hash_token(refresh_cookie)
    if auth_session.revoked_at is not None:
        await session.execute(
            update(RefreshSession)
            .where(
                RefreshSession.family_id == auth_session.family_id,
                RefreshSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        await session.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INVALID_TOKEN)
    if not secrets.compare_digest(auth_session.token_hash, old_token_hash):
        await session.execute(
            update(RefreshSession)
            .where(
                RefreshSession.family_id == auth_session.family_id,
                RefreshSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        await session.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INVALID_TOKEN)
    if _as_utc(auth_session.expires_at) <= now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INVALID_TOKEN)
    if not secrets.compare_digest(auth_session.csrf_token_hash, hash_token(csrf_cookie or "")):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed.")

    user = await session.get(User, user_id)
    if user is None or user.status != "active":
        auth_session.revoked_at = now
        await session.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is not available for authentication.",
        )

    new_refresh_token = create_refresh_token(user_id, session_id)
    new_csrf = new_csrf_token()
    settings = get_settings()
    rotated = await session.execute(
        update(RefreshSession)
        .where(
            RefreshSession.id == session_id,
            RefreshSession.token_hash == old_token_hash,
            RefreshSession.revoked_at.is_(None),
        )
        .values(
            token_hash=hash_token(new_refresh_token),
            csrf_token_hash=hash_token(new_csrf),
            expires_at=now + timedelta(days=settings.REFRESH_TOKEN_TTL_DAYS),
        )
    )
    if rotated.rowcount != 1:
        await session.execute(
            update(RefreshSession)
            .where(
                RefreshSession.family_id == auth_session.family_id,
                RefreshSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        await session.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INVALID_TOKEN)

    await session.commit()
    _set_auth_cookies(response, new_refresh_token, new_csrf)
    return TokenResponse(access_token=create_access_token(user_id), csrf_token=new_csrf)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response,
    session: SessionDep,
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
    csrf_cookie: str | None = Cookie(default=None, alias=CSRF_COOKIE),
    csrf_header: str | None = Header(default=None, alias=CSRF_HEADER),
) -> Response:
    if not refresh_cookie and not csrf_cookie and not csrf_header:
        _clear_auth_cookies(response)
        response.status_code = status.HTTP_204_NO_CONTENT
        return response
    _check_csrf(csrf_cookie, csrf_header)
    if refresh_cookie:
        claims = decode_token(refresh_cookie, "refresh")
        session_id = _claim_uuid(claims, "sid") if claims else None
        user_id = _claim_uuid(claims, "sub") if claims else None
        if session_id is not None and user_id is not None:
            auth_session = await session.get(RefreshSession, session_id)
            if auth_session is not None and auth_session.user_id == user_id:
                if not secrets.compare_digest(
                    auth_session.csrf_token_hash, hash_token(csrf_cookie or "")
                ):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="CSRF validation failed.",
                    )
                if auth_session.revoked_at is None:
                    auth_session.revoked_at = _now()
                    await session.commit()

    _clear_auth_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
