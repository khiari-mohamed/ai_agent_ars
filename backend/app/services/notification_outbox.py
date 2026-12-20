from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update

from app.core.logging import get_logger
from app.db.session import AsyncSessionLocal
from app.models.db.notification_outbox import NotificationOutbox

logger = get_logger(__name__)


async def enqueue_notification(
    *,
    kind: str,
    payload: dict[str, Any],
    ticket_id: uuid.UUID | None = None,
    conversation_id: uuid.UUID | None = None,
) -> uuid.UUID:
    async with AsyncSessionLocal() as db:
        item = NotificationOutbox(
            kind=kind,
            payload=payload,
            ticket_id=ticket_id,
            conversation_id=conversation_id,
            status="PENDING",
        )
        db.add(item)
        await db.commit()
        await db.refresh(item)
        logger.info(
            "notification_outbox_enqueued",
            kind=kind,
            outbox_id=str(item.id),
        )
        return item.id


async def list_pending(limit: int = 100) -> list[NotificationOutbox]:
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(NotificationOutbox)
            .where(
                NotificationOutbox.status == "PENDING",
                (
                    NotificationOutbox.next_attempt_at.is_(None)
                    | (NotificationOutbox.next_attempt_at <= datetime.now(UTC))
                ),
            )
            .order_by(NotificationOutbox.created_at)
            .limit(limit)
        )
        return list(result.scalars().all())


async def mark_notification(
    item_id: uuid.UUID,
    *,
    status: str,
    error: str | None = None,
    next_attempt_at: datetime | None = None,
) -> None:
    async with AsyncSessionLocal() as db:
        values: dict[str, Any] = {
            "status": status,
            "last_error": error,
            "attempt_count": NotificationOutbox.attempt_count + 1,
            "updated_at": datetime.now(UTC),
        }
        if status == "SENT":
            values["sent_at"] = datetime.now(UTC)
        if next_attempt_at is not None:
            values["next_attempt_at"] = next_attempt_at
        await db.execute(
            update(NotificationOutbox)
            .where(NotificationOutbox.id == item_id)
            .values(**values)
        )
        await db.commit()


async def process_pending_notifications(limit: int = 20) -> tuple[int, int]:
    """Dispatch PENDING rows once; external clients remain configured explicitly."""
    from app.integrations.crm.client import get_crm_client, CRMMockClient
    from app.integrations.sms.client import get_sms_client, SMSMockClient

    crm = get_crm_client()
    sms = get_sms_client()
    sent = 0
    failed = 0
    items = await list_pending(limit=limit)
    for item in items:
        try:
            if item.kind == "CRM_TICKET":
                if isinstance(crm, CRMMockClient):
                    raise RuntimeError("CRM real integration not configured")
                await crm.create_ticket(item.payload)
            elif item.kind == "SMS_TICKET_REFERENCE":
                if isinstance(sms, SMSMockClient):
                    raise RuntimeError("SMS real integration not configured")
                await sms.send_notification(
                    str(item.payload["phone"]),
                    (
                        f"ARS Tunisie: votre reclamation "
                        f"{item.payload['reference']} a ete enregistrée."
                    ),
                )
            elif item.kind == "SMS_CALLBACK":
                if isinstance(sms, SMSMockClient):
                    raise RuntimeError("SMS real integration not configured")
                await sms.send_notification(
                    str(item.payload["phone"]),
                    str(item.payload.get("message", "ARS Tunisie vous rappellera.")),
                )
            else:
                raise RuntimeError(f"unknown notification kind: {item.kind}")
            await mark_notification(item.id, status="SENT")
            sent += 1
        except Exception as exc:
            attempts = item.attempt_count + 1
            retry_seconds = min(3600, 60 * (2 ** min(attempts, 6)))
            status = "FAILED" if attempts >= 10 else "PENDING"
            await mark_notification(
                item.id,
                status=status,
                error=f"{type(exc).__name__}: {exc}",
                next_attempt_at=datetime.now(UTC) + timedelta(seconds=retry_seconds),
            )
            failed += 1
            logger.warning(
                "notification_outbox_failed",
                kind=item.kind,
                outbox_id=str(item.id),
                attempts=attempts,
            )
    return sent, failed
