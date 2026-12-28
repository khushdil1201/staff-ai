from email.message import EmailMessage
from urllib.parse import urlencode, urlsplit, urlunsplit

import aiosmtplib

from staffai.core.config import get_settings


class EmailDeliveryError(Exception):
    pass


async def _send_token_email(
    email: str,
    token: str,
    url: str,
    subject: str,
    instructions: str,
) -> None:
    settings = get_settings()
    if not settings.SMTP_HOST:
        raise EmailDeliveryError("SMTP is not configured")

    parts = urlsplit(url)
    token_query = urlencode({"token": token})
    query = f"{parts.query}&{token_query}" if parts.query else token_query
    action_url = urlunsplit(
        (
            parts.scheme,
            parts.netloc,
            parts.path,
            query,
            parts.fragment,
        )
    )
    message = EmailMessage()
    message["From"] = settings.EMAIL_FROM
    message["To"] = email
    message["Subject"] = subject
    message.set_content(
        f"{instructions}\n\n"
        f"{action_url}\n\n"
        "If you did not request this, you can ignore this message."
    )

    try:
        await aiosmtplib.send(
            message,
            hostname=settings.SMTP_HOST,
            port=settings.SMTP_PORT,
            username=settings.SMTP_USERNAME,
            password=(
                settings.SMTP_PASSWORD.get_secret_value() if settings.SMTP_PASSWORD else None
            ),
            use_tls=settings.SMTP_USE_TLS,
            start_tls=settings.SMTP_START_TLS,
            timeout=settings.SMTP_TIMEOUT,
        )
    except (aiosmtplib.SMTPException, OSError, TimeoutError) as exc:
        raise EmailDeliveryError("SMTP delivery failed") from exc


async def send_verification_email(email: str, token: str) -> None:
    settings = get_settings()
    await _send_token_email(
        email,
        token,
        settings.EMAIL_VERIFICATION_URL,
        "Confirm your StaffAI email",
        "Confirm your email address using the following link:",
    )


async def send_password_reset_email(email: str, token: str) -> None:
    settings = get_settings()
    await _send_token_email(
        email,
        token,
        settings.PASSWORD_RESET_URL,
        "Reset your StaffAI password",
        "Reset your password using the following link:",
    )


async def send_invitation_email(email: str, token: str, organization_name: str) -> None:
    settings = get_settings()
    await _send_token_email(
        email,
        token,
        settings.EMAIL_VERIFICATION_URL,
        f"Invitation to {organization_name}",
        f"You have been invited to {organization_name}. Accept using:",
    )
