import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import TypeAlias

import httpx
import jwt
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from staffai.api.dependencies.database import get_db_session
from staffai.api.routes import auth
from staffai.core.config import get_settings
from staffai.infrastructure.database.base import Base
from staffai.main import app
from staffai.modules.identity.models import (
    EmailVerification,
    Membership,
    Organization,
    PasswordReset,
    RefreshSession,
    Role,
    User,
)
from staffai.modules.identity.security import hash_password, hash_token


Scenario: TypeAlias = Callable[
    [httpx.AsyncClient, async_sessionmaker[AsyncSession]], Awaitable[None]
]


@pytest.fixture
def run_auth_test() -> Callable[[Scenario], None]:
    def run(scenario: Scenario) -> None:
        async def execute() -> None:
            engine = create_async_engine("sqlite+aiosqlite:///:memory:")
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            session_factory = async_sessionmaker(engine, expire_on_commit=False)
            async with session_factory() as session:
                session.add_all(
                    [
                        Role(
                            id=uuid.UUID("00000000-0000-4000-8000-000000000001"),
                            name="owner",
                        ),
                        Role(
                            id=uuid.UUID("00000000-0000-4000-8000-000000000002"),
                            name="manager",
                        ),
                        Role(
                            id=uuid.UUID("00000000-0000-4000-8000-000000000003"),
                            name="operator",
                        ),
                    ]
                )
                await session.commit()

            async def override_session():
                async with session_factory() as session:
                    yield session

            app.dependency_overrides[get_db_session] = override_session
            try:
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    base_url="https://testserver",
                ) as client:
                    await scenario(client, session_factory)
            finally:
                app.dependency_overrides.pop(get_db_session, None)
                await engine.dispose()

        asyncio.run(execute())

    return run


async def add_user(
    session_factory: async_sessionmaker[AsyncSession],
    email: str,
    status: str = "active",
) -> User:
    user = User(
        email=email,
        password_hash=hash_password("correct-horse-battery-staple"),
        status=status,
    )
    async with session_factory() as session:
        session.add(user)
        await session.commit()
        await session.refresh(user)
    return user


def test_registration_verification_and_duplicate_are_safe(
    run_auth_test: Callable[[Scenario], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_tokens: list[tuple[str, str]] = []

    async def capture_email(email: str, token: str) -> None:
        sent_tokens.append((email, token))

    monkeypatch.setattr(auth, "send_verification_email", capture_email)

    async def scenario(
        client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        payload = {
            "email": "Owner@Example.com",
            "password": "correct-horse-battery-staple",
            "organization_name": "  Example Studio  ",
        }
        first = await client.post("/api/v1/auth/register", json=payload)
        duplicate = await client.post(
            "/api/v1/auth/register", json={**payload, "email": "owner@example.com"}
        )

        assert first.status_code == duplicate.status_code == 202
        assert first.json() == duplicate.json()
        assert len(sent_tokens) == 1
        assert sent_tokens[0][0] == "owner@example.com"

        async with session_factory() as session:
            user = await session.scalar(select(User).where(User.email == "owner@example.com"))
            organization = await session.scalar(select(Organization))
            membership = await session.scalar(select(Membership))
            verification = await session.scalar(select(EmailVerification))
            assert user is not None and user.status == "pending"
            assert user.password_hash != payload["password"]
            assert user.password_hash.startswith("$argon2id$")
            assert organization is not None and organization.name == "Example Studio"
            assert membership is not None
            assert str(membership.role_id) == "00000000-0000-4000-8000-000000000001"
            assert verification is not None
            assert verification.token_hash != sent_tokens[0][1]

        verified = await client.post("/api/v1/auth/verify-email", json={"token": sent_tokens[0][1]})
        replayed = await client.post("/api/v1/auth/verify-email", json={"token": sent_tokens[0][1]})
        assert verified.status_code == 200
        assert replayed.status_code == 400

    run_auth_test(scenario)


def test_smtp_failure_is_explicit_and_keeps_pending_account(
    run_auth_test: Callable[[Scenario], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    leaked_values: list[str] = []

    async def fail_delivery(email: str, token: str) -> None:
        leaked_values.extend((email, token))
        raise auth.EmailDeliveryError(f"private SMTP detail for {email}: {token}")

    monkeypatch.setattr(auth, "send_verification_email", fail_delivery)

    async def scenario(
        client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        response = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "pending@example.com",
                "password": "correct-horse-battery-staple",
                "organization_name": "Pending Studio",
            },
        )
        assert response.status_code == 503
        assert "private SMTP detail" not in response.text
        assert all(value not in response.text for value in leaked_values)
        async with session_factory() as session:
            user = await session.scalar(select(User))
            assert user is not None and user.status == "pending"
            assert await session.scalar(select(EmailVerification)) is not None

    run_auth_test(scenario)


def test_login_rejects_bad_credentials_and_unverified_accounts(
    run_auth_test: Callable[[Scenario], None],
) -> None:
    async def scenario(
        client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        await add_user(session_factory, "active@example.com")
        await add_user(session_factory, "pending@example.com", status="pending")
        await add_user(session_factory, "suspended@example.com", status="suspended")

        invalid_email = await client.post(
            "/api/v1/auth/login",
            json={"email": "missing@example.com", "password": "correct-horse-battery-staple"},
        )
        invalid_password = await client.post(
            "/api/v1/auth/login",
            json={"email": "active@example.com", "password": "incorrect-password"},
        )
        assert invalid_email.status_code == invalid_password.status_code == 401
        assert invalid_email.json() == invalid_password.json()

        for email in ("pending@example.com", "suspended@example.com"):
            response = await client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "correct-horse-battery-staple"},
            )
            assert response.status_code == 403

        active = await client.post(
            "/api/v1/auth/login",
            json={
                "email": "active@example.com",
                "password": "correct-horse-battery-staple",
            },
        )
        assert active.status_code == 200
        assert active.json()["token_type"] == "bearer"
        assert "refresh" not in active.json()
        claims = jwt.decode(
            active.json()["access_token"],
            get_settings().JWT_SECRET.get_secret_value(),
            algorithms=["HS256"],
        )
        assert claims["type"] == "access"
        assert set(claims) == {"sub", "iat", "exp", "jti", "type"}
        assert "staffai_refresh" in active.cookies
        cookie_header = active.headers.get_list("set-cookie")
        refresh_header = next(value for value in cookie_header if "staffai_refresh=" in value)
        assert "httponly" in refresh_header.lower()
        assert "secure" in refresh_header.lower()
        assert "samesite=lax" in refresh_header.lower()
        assert "path=/api/v1/auth" in refresh_header.lower()

    run_auth_test(scenario)


def test_refresh_rotates_tokens_and_replay_revokes_the_family(
    run_auth_test: Callable[[Scenario], None],
) -> None:
    async def scenario(
        client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        await add_user(session_factory, "refresh@example.com")
        login = await client.post(
            "/api/v1/auth/login",
            json={
                "email": "refresh@example.com",
                "password": "correct-horse-battery-staple",
            },
        )
        old_refresh = login.cookies.get(auth.REFRESH_COOKIE)
        old_csrf = login.json()["csrf_token"]
        assert old_refresh is not None
        missing_csrf = await client.post("/api/v1/auth/refresh")
        assert missing_csrf.status_code == 403

        refreshed = await client.post("/api/v1/auth/refresh", headers={auth.CSRF_HEADER: old_csrf})
        assert refreshed.status_code == 200
        assert "refresh" not in refreshed.json()
        new_refresh = refreshed.cookies.get(auth.REFRESH_COOKIE)
        new_csrf = refreshed.json()["csrf_token"]
        assert new_refresh and new_refresh != old_refresh

        client.cookies.clear()
        replay = await client.post(
            "/api/v1/auth/refresh",
            headers={
                auth.CSRF_HEADER: old_csrf,
                "Cookie": (f"{auth.REFRESH_COOKIE}={old_refresh}; {auth.CSRF_COOKIE}={old_csrf}"),
            },
        )
        assert replay.status_code == 401
        family_after_replay = await client.post(
            "/api/v1/auth/refresh",
            headers={
                auth.CSRF_HEADER: new_csrf,
                "Cookie": (f"{auth.REFRESH_COOKIE}={new_refresh}; {auth.CSRF_COOKIE}={new_csrf}"),
            },
        )
        assert family_after_replay.status_code == 401
        async with session_factory() as session:
            auth_session = await session.scalar(select(RefreshSession))
            assert auth_session is not None and auth_session.revoked_at is not None
            assert auth_session.token_hash != new_refresh
            assert auth_session.csrf_token_hash != new_csrf

    run_auth_test(scenario)


def test_logout_requires_csrf_revokes_session_and_clears_cookies(
    run_auth_test: Callable[[Scenario], None],
) -> None:
    async def scenario(
        client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        await add_user(session_factory, "logout@example.com")
        login = await client.post(
            "/api/v1/auth/login",
            json={
                "email": "logout@example.com",
                "password": "correct-horse-battery-staple",
            },
        )
        csrf = login.json()["csrf_token"]
        rejected = await client.post("/api/v1/auth/logout")
        assert rejected.status_code == 403

        logged_out = await client.post("/api/v1/auth/logout", headers={auth.CSRF_HEADER: csrf})
        assert logged_out.status_code == 204
        repeated_logout = await client.post("/api/v1/auth/logout")
        assert repeated_logout.status_code == 204
        assert any(
            "staffai_refresh=" in value and "max-age=0" in value.lower()
            for value in logged_out.headers.get_list("set-cookie")
        )
        async with session_factory() as session:
            auth_session = await session.scalar(select(RefreshSession))
            assert auth_session is not None and auth_session.revoked_at is not None

    run_auth_test(scenario)


def test_expired_verification_token_is_rejected(
    run_auth_test: Callable[[Scenario], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    verification_tokens: list[str] = []
    verification_recipients: list[str] = []

    async def capture_email(email: str, token: str) -> None:
        verification_recipients.append(email)
        verification_tokens.append(token)

    monkeypatch.setattr(auth, "send_verification_email", capture_email)

    async def scenario(
        client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        await client.post(
            "/api/v1/auth/register",
            json={
                "email": "expired@example.com",
                "password": "correct-horse-battery-staple",
                "organization_name": "Expired Studio",
            },
        )
        assert verification_recipients == ["expired@example.com"]
        async with session_factory() as session:
            verification = await session.scalar(select(EmailVerification))
            assert verification is not None
            verification.expires_at = datetime.now(UTC) - timedelta(minutes=1)
            await session.commit()

        response = await client.post(
            "/api/v1/auth/verify-email", json={"token": verification_tokens[0]}
        )
        assert response.status_code == 400
        async with session_factory() as session:
            user = await session.scalar(select(User))
            assert user is not None and user.status == "pending"

    run_auth_test(scenario)


def test_resend_rotates_verification_token_without_disclosing_accounts(
    run_auth_test: Callable[[Scenario], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_tokens: list[str] = []
    sent_recipients: list[str] = []

    async def capture_email(email: str, token: str) -> None:
        sent_recipients.append(email)
        sent_tokens.append(token)

    monkeypatch.setattr(auth, "send_verification_email", capture_email)

    async def scenario(
        client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        registration = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "resend@example.com",
                "password": "correct-horse-battery-staple",
                "organization_name": "Resend Studio",
            },
        )
        assert registration.status_code == 202
        original_token = sent_tokens[0]

        pending = await client.post(
            "/api/v1/auth/verification/resend",
            json={"email": "resend@example.com"},
        )
        unknown = await client.post(
            "/api/v1/auth/verification/resend",
            json={"email": "unknown@example.com"},
        )
        assert pending.status_code == unknown.status_code == 202
        assert pending.json() == unknown.json()
        assert len(sent_tokens) == 2
        assert sent_recipients == ["resend@example.com", "resend@example.com"]
        assert sent_tokens[1] != original_token

        old_token = await client.post("/api/v1/auth/verify-email", json={"token": original_token})
        new_token = await client.post("/api/v1/auth/verify-email", json={"token": sent_tokens[1]})
        assert old_token.status_code == 400
        assert new_token.status_code == 200
        async with session_factory() as session:
            verification_records = list(await session.scalars(select(EmailVerification)))
            assert all(record.consumed_at is not None for record in verification_records)

    run_auth_test(scenario)


def test_password_recovery_is_neutral_one_time_and_revokes_sessions(
    run_auth_test: Callable[[Scenario], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reset_tokens: list[str] = []
    reset_recipients: list[str] = []

    async def capture_reset_email(email: str, token: str) -> None:
        reset_recipients.append(email)
        reset_tokens.append(token)

    monkeypatch.setattr(auth, "send_password_reset_email", capture_reset_email)

    async def scenario(
        client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        await add_user(session_factory, "reset@example.com")
        login = await client.post(
            "/api/v1/auth/login",
            json={
                "email": "reset@example.com",
                "password": "correct-horse-battery-staple",
            },
        )
        assert login.status_code == 200

        known = await client.post(
            "/api/v1/auth/password/forgot", json={"email": "reset@example.com"}
        )
        unknown = await client.post(
            "/api/v1/auth/password/forgot", json={"email": "unknown@example.com"}
        )
        assert known.status_code == unknown.status_code == 202
        assert known.json() == unknown.json()
        assert len(reset_tokens) == 1
        assert reset_recipients == ["reset@example.com"]

        reset = await client.post(
            "/api/v1/auth/password/reset",
            json={
                "token": reset_tokens[0],
                "new_password": "a-new-password-that-is-long-enough",
            },
        )
        replay = await client.post(
            "/api/v1/auth/password/reset",
            json={
                "token": reset_tokens[0],
                "new_password": "another-new-password-long-enough",
            },
        )
        assert reset.status_code == 200
        assert any(
            "staffai_refresh=" in value and "max-age=0" in value.lower()
            for value in reset.headers.get_list("set-cookie")
        )
        assert replay.status_code == 400
        async with session_factory() as session:
            existing_sessions = list(await session.scalars(select(RefreshSession)))
            assert len(existing_sessions) == 1
            assert existing_sessions[0].revoked_at is not None

        old_password = await client.post(
            "/api/v1/auth/login",
            json={
                "email": "reset@example.com",
                "password": "correct-horse-battery-staple",
            },
        )
        new_password = await client.post(
            "/api/v1/auth/login",
            json={
                "email": "reset@example.com",
                "password": "a-new-password-that-is-long-enough",
            },
        )
        assert old_password.status_code == 401
        assert new_password.status_code == 200
        async with session_factory() as session:
            reset_record = await session.scalar(select(PasswordReset))
            auth_sessions = list(await session.scalars(select(RefreshSession)))
            assert reset_record is not None and reset_record.consumed_at is not None
            assert reset_record.token_hash != reset_tokens[0]
            assert len(auth_sessions) == 2
            assert sum(auth_session.revoked_at is not None for auth_session in auth_sessions) == 1

    run_auth_test(scenario)


def test_expired_password_reset_token_does_not_change_password(
    run_auth_test: Callable[[Scenario], None],
) -> None:
    async def scenario(
        client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        user = await add_user(session_factory, "expired-reset@example.com")
        raw_token = "one-time-password-reset-token-with-sufficient-length"
        async with session_factory() as session:
            session.add(
                PasswordReset(
                    user_id=user.id,
                    token_hash=hash_token(raw_token),
                    expires_at=datetime.now(UTC) - timedelta(minutes=1),
                )
            )
            await session.commit()

        response = await client.post(
            "/api/v1/auth/password/reset",
            json={
                "token": raw_token,
                "new_password": "a-new-password-that-is-long-enough",
            },
        )
        login = await client.post(
            "/api/v1/auth/login",
            json={
                "email": "expired-reset@example.com",
                "password": "correct-horse-battery-staple",
            },
        )
        assert response.status_code == 400
        assert login.status_code == 200

    run_auth_test(scenario)
