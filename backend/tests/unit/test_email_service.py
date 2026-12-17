from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from app.core.config import settings
from app.models.schemas.conversation import EmailDraftSchema
from app.services.email_service import EmailDeliveryError, _build_message, send_email


def _draft(**overrides: object) -> EmailDraftSchema:
    values: dict[str, object] = {
        "subject": "Suivi de réclamation",
        "to": ["reclamations@ars.tn"],
        "cc": [],
        "body": "Veuillez traiter le dossier.",
        "actions_requises": [],
        "generated_at": datetime.now(timezone.utc),
        "validated": True,
        "validated_by": "Agent",
    }
    values.update(overrides)
    return EmailDraftSchema.model_validate(values)


def test_message_rejects_recipients_outside_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "SMTP_ALLOWED_RECIPIENTS", "reclamations@ars.tn")

    with pytest.raises(EmailDeliveryError, match="outside the allowlist"):
        _build_message(_draft(to=["outside@example.com"]))


def test_message_includes_reviewed_recipients(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "SMTP_ALLOWED_RECIPIENTS", "reclamations@ars.tn")

    message = _build_message(_draft())

    assert message["To"] == "reclamations@ars.tn"
    assert message["Subject"] == "Suivi de réclamation"


@pytest.mark.asyncio
async def test_send_email_uses_configured_smtp(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "SMTP_ALLOWED_RECIPIENTS", "reclamations@ars.tn")
    client = MagicMock()
    client.__enter__.return_value = client
    client.send_message.return_value = {}
    with patch("app.services.email_service.smtplib.SMTP", return_value=client):
        await send_email(_draft())

    client.starttls.assert_called_once()
    client.send_message.assert_called_once()
