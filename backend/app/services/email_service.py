from __future__ import annotations

import asyncio
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings
from app.models.schemas.conversation import EmailDraftSchema


class EmailDeliveryError(RuntimeError):
    pass


def _allowed_recipients() -> set[str]:
    return {
        address.strip().casefold()
        for address in settings.SMTP_ALLOWED_RECIPIENTS.split(",")
        if address.strip()
    }


def validate_recipients(draft: EmailDraftSchema) -> None:
    recipients = [str(address).casefold() for address in (*draft.to, *draft.cc)]
    allowed = _allowed_recipients()
    if not draft.to:
        raise EmailDeliveryError("Email draft has no primary recipient")
    if not allowed:
        raise EmailDeliveryError("SMTP_ALLOWED_RECIPIENTS is not configured")
    if any(address not in allowed for address in recipients):
        raise EmailDeliveryError("Email draft contains a recipient outside the allowlist")


def _build_message(draft: EmailDraftSchema) -> EmailMessage:
    validate_recipients(draft)
    if "\r" in draft.subject or "\n" in draft.subject:
        raise EmailDeliveryError("Email subject contains invalid header characters")

    message = EmailMessage()
    message["From"] = settings.SMTP_FROM
    message["To"] = ", ".join(str(address) for address in draft.to)
    if draft.cc:
        message["Cc"] = ", ".join(str(address) for address in draft.cc)
    message["Subject"] = draft.subject
    message.set_content(draft.body)
    return message


def _send_sync(draft: EmailDraftSchema) -> None:
    if not settings.SMTP_HOST.strip():
        raise EmailDeliveryError("SMTP_HOST is not configured")
    if bool(settings.SMTP_USER) != bool(settings.SMTP_PASSWORD):
        raise EmailDeliveryError("SMTP_USER and SMTP_PASSWORD must be configured together")

    message = _build_message(draft)
    try:
        with smtplib.SMTP(
            settings.SMTP_HOST,
            settings.SMTP_PORT,
            timeout=settings.SMTP_TIMEOUT_SECONDS,
        ) as client:
            client.ehlo()
            if settings.SMTP_TLS:
                client.starttls(context=ssl.create_default_context())
                client.ehlo()
            if settings.SMTP_USER:
                client.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            refused = client.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise EmailDeliveryError("SMTP delivery failed") from exc
    if refused:
        raise EmailDeliveryError("SMTP refused one or more recipients")


async def send_email(draft: EmailDraftSchema) -> None:
    await asyncio.to_thread(_send_sync, draft)
