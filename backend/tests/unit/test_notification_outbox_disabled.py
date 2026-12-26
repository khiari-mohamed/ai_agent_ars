from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.integrations.crm import client as crm_client
from app.integrations.sms import client as sms_client
from app.services import notification_outbox


@pytest.mark.asyncio
async def test_unconfigured_providers_leave_notifications_queued(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(crm_client, "crm_is_configured", lambda: False)
    monkeypatch.setattr(sms_client, "sms_is_configured", lambda: False)

    async def unexpected_list_pending(*args: object, **kwargs: object) -> list[object]:
        raise AssertionError("disabled providers must not load or dispatch outbox items")

    monkeypatch.setattr(notification_outbox, "list_pending", unexpected_list_pending)

    assert await notification_outbox.process_pending_notifications() == (0, 0)


@pytest.mark.asyncio
async def test_sms_processing_is_not_blocked_by_disabled_crm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(crm_client, "crm_is_configured", lambda: False)
    monkeypatch.setattr(sms_client, "sms_is_configured", lambda: True)
    item = SimpleNamespace(
        id=uuid4(),
        kind="SMS_CALLBACK",
        payload={"phone": "+21600000000", "message": "Call back"},
        attempt_count=0,
    )
    captured_kinds: tuple[str, ...] | None = None
    sent: list[tuple[str, str]] = []
    marked: list[tuple[object, str]] = []

    async def list_sms_pending(
        limit: int,
        kinds: tuple[str, ...] | None = None,
    ) -> list[SimpleNamespace]:
        nonlocal captured_kinds
        captured_kinds = kinds
        return [item]

    class FakeSMSClient:
        async def send_notification(self, phone: str, message: str) -> bool:
            sent.append((phone, message))
            return True

    async def mark(
        item_id: object,
        *,
        status: str,
        error: str | None = None,
        next_attempt_at: object | None = None,
    ) -> None:
        marked.append((item_id, status))

    monkeypatch.setattr(notification_outbox, "list_pending", list_sms_pending)
    monkeypatch.setattr(notification_outbox, "mark_notification", mark)
    monkeypatch.setattr(sms_client, "get_sms_client", FakeSMSClient)

    assert await notification_outbox.process_pending_notifications() == (1, 0)
    assert captured_kinds == ("SMS_TICKET_REFERENCE", "SMS_CALLBACK")
    assert sent == [("+21600000000", "Call back")]
    assert marked == [(item.id, "SENT")]
