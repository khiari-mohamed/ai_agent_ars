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


async def list_pending(
    limit: int = 100, kinds: tuple[str, ...] | None = None
) -> list[NotificationOutbox]:
    async with AsyncSessionLocal() as db:
        conditions = [NotificationOutbox.kind.in_(kinds)] if kinds else []
        result = await db.execute(
            select(NotificationOutbox)
            .where(
                *conditions,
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


async def build_crm_payload(item: NotificationOutbox) -> dict[str, Any]:
    """Full ticket content for the CRM. The enqueue-time payload only carries the
    reference; the claim itself is read from the stored ticket so nothing is lost."""
    from app.db.session import AsyncSessionLocal
    from app.models.db.ticket import Ticket, format_reference

    if item.ticket_id is None:
        raise RuntimeError("CRM notification without ticket_id")
    async with AsyncSessionLocal() as db:
        ticket = await db.get(Ticket, item.ticket_id)
    if ticket is None:
        raise RuntimeError("ticket not found for CRM notification")
    return {
        "reference": format_reference(ticket.number),
        "category": ticket.category,
        "priority": ticket.priority,
        "urgency": ticket.urgency,
        "subject": ticket.subject,
        "description": ticket.description,
        "channel": ticket.channel,
        "language": ticket.language,
        "insured": {
            "cin": ticket.assure_cin,
            "full_name": ticket.assure_nom_complet,
            "phone": ticket.assure_telephone,
            "company": ticket.societe,
            "matricule": ticket.matricule,
            "bs_number": ticket.numero_bs,
        },
        "callback": {
            "requested": ticket.callback_requested,
            "status": ticket.callback_status,
            "phone": ticket.callback_phone,
        },
        "intake": ticket.intake or {},
        "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
    }


async def process_pending_notifications(limit: int = 20) -> tuple[int, int]:
    """Dispatch PENDING rows once.

    Only kinds whose provider is configured are loaded; events for an unconfigured
    provider stay PENDING (held) instead of failing and burning retries, and are sent
    as soon as credentials exist.
    """
    from app.integrations.crm import client as crm_module
    from app.integrations.sms import client as sms_module

    crm_enabled = crm_module.crm_is_configured()
    sms_enabled = sms_module.sms_is_configured()
    kinds: list[str] = []
    if crm_enabled:
        kinds.append("CRM_TICKET")
    if sms_enabled:
        kinds.extend(("SMS_TICKET_REFERENCE", "SMS_CALLBACK"))
    if not kinds:
        return 0, 0

    crm = crm_module.get_crm_client() if crm_enabled else None
    sms = sms_module.get_sms_client() if sms_enabled else None
    sent = 0
    failed = 0
    items = await list_pending(limit=limit, kinds=tuple(kinds))
    for item in items:
        try:
            if item.kind == "CRM_TICKET" and crm is not None:
                await crm.create_ticket(await build_crm_payload(item))
            elif item.kind == "SMS_TICKET_REFERENCE" and sms is not None:
                await sms.send_notification(
                    str(item.payload["phone"]),
                    (
                        f"ARS Tunisie: votre reclamation "
                        f"{item.payload['reference']} a ete enregistrée."
                    ),
                )
            elif item.kind == "SMS_CALLBACK" and sms is not None:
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
