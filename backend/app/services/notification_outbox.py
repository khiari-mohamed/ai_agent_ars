from __future__ import annotations

import uuid
from datetime import UTC, datetime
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
        await db.execute(
            update(NotificationOutbox)
            .where(NotificationOutbox.id == item_id)
            .values(**values)
        )
        await db.commit()
