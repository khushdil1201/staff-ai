import asyncio
from email.message import EmailMessage
from typing import Any

import aiosmtplib
import pytest

from staffai.core.config import Settings
from staffai.modules.identity import email


def test_verification_email_uses_configured_smtp_without_logging_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        POSTGRES_PASSWORD="test-only-password",
        SMTP_HOST="smtp.example.test",
        SMTP_PORT=465,
        SMTP_USERNAME="mailer",
        SMTP_PASSWORD="smtp-secret",
        SMTP_USE_TLS=True,
        SMTP_START_TLS=False,
        EMAIL_FROM="noreply@example.test",
        EMAIL_VERIFICATION_URL="https://app.example.test/verify",
    )
    monkeypatch.setattr(email, "get_settings", lambda: settings)
    calls: dict[str, Any] = {}

    async def capture_send(
        message: EmailMessage, **kwargs: object
    ) -> tuple[dict[str, object], str]:
        calls["message"] = message
        calls["kwargs"] = kwargs
        return {}, "sent"

    monkeypatch.setattr(aiosmtplib, "send", capture_send)

    asyncio.run(email.send_verification_email("user@example.test", "one-time-token"))

    message = calls["message"]
    assert isinstance(message, EmailMessage)
    assert "one-time-token" in message.get_content()
    assert calls["kwargs"] == {
        "hostname": "smtp.example.test",
        "port": 465,
        "username": "mailer",
        "password": "smtp-secret",
        "use_tls": True,
        "start_tls": False,
        "timeout": 10.0,
    }


def test_verification_email_fails_when_smtp_is_not_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(POSTGRES_PASSWORD="test-only-password")
    monkeypatch.setattr(email, "get_settings", lambda: settings)

    with pytest.raises(email.EmailDeliveryError, match="SMTP is not configured"):
        asyncio.run(email.send_verification_email("user@example.test", "one-time-token"))


def test_password_reset_email_uses_its_configured_frontend_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        POSTGRES_PASSWORD="test-only-password",
        SMTP_HOST="smtp.example.test",
        PASSWORD_RESET_URL="https://app.example.test/reset",
    )
    monkeypatch.setattr(email, "get_settings", lambda: settings)
    messages: list[EmailMessage] = []
    delivery_options: list[dict[str, object]] = []

    async def capture_send(
        message: EmailMessage, **kwargs: object
    ) -> tuple[dict[str, object], str]:
        messages.append(message)
        delivery_options.append(kwargs)
        return {}, "sent"

    monkeypatch.setattr(aiosmtplib, "send", capture_send)
    asyncio.run(email.send_password_reset_email("user@example.test", "reset-token"))

    assert len(messages) == 1
    assert messages[0]["Subject"] == "Reset your StaffAI password"
    assert "https://app.example.test/reset?token=reset-token" in messages[0].get_content()
    assert delivery_options[0]["hostname"] == "smtp.example.test"
