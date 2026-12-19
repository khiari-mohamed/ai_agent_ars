"""Persist ticket intake incrementally so disconnects do not lose captured fields."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Mapping
from functools import lru_cache
from typing import Any

from sqlalchemy import update
from sqlalchemy.exc import SQLAlchemyError

from app.core.audit import audit
from app.core.logging import get_logger
from app.db.repositories.audit_repo import AuditRepository
from app.db.repositories.ticket_repo import SavedTicket, TicketRepository
from app.db.session import AsyncSessionLocal
from app.models.db.conversation import Conversation
from app.services.notification_outbox import enqueue_notification

logger = get_logger(__name__)
_SAVE_ATTEMPTS = 3


class TicketIntakeService:
    async def save(
        self,
        conversation_id: str,
        info: Mapping[str, Any],
        *,
        channel: str,
        language: str,
        finalize: bool = False,
    ) -> SavedTicket | None:
        conversation_uuid = uuid.UUID(conversation_id)
        saved: SavedTicket | None = None
        for attempt in range(_SAVE_ATTEMPTS):
            try:
                async with AsyncSessionLocal() as db:
                    saved = await TicketRepository(db).upsert_for_conversation(
                        conversation_uuid,
                        info,
                        channel=channel,
                        language=language,
                        finalize=finalize,
                    )
                    conversation_values: dict[str, Any] = {}
                    if info.get("adherent_nom"):
                        conversation_values["assure_nom"] = info["adherent_nom"]
                    if info.get("cin"):
                        conversation_values["assure_cin"] = info["cin"]
                    if finalize and saved is not None:
                        conversation_values["ticket_id"] = saved.reference
                    if conversation_values:
                        await db.execute(
                            update(Conversation)
                            .where(Conversation.id == conversation_uuid)
                            .values(**conversation_values)
                        )
                    if finalize and saved is not None:
                        await AuditRepository(db).write(
                            audit.build_event(
                                event_type="TICKET_CREATED",
                                actor_type="SYSTEM",
                                actor_id=conversation_id,
                                action="finalize_ticket_intake",
                                resource=f"ticket:{saved.id}",
                                result="SUCCESS",
                                ip_address="unknown",
                                conversation_id=conversation_id,
                                details={"reference": saved.reference, "channel": channel},
                            )
                        )
                    await db.commit()
                    if finalize and saved is not None:
                        try:
                            await enqueue_notification(
                                kind="CRM_TICKET",
                                ticket_id=saved.id,
                                conversation_id=conversation_uuid,
                                payload={
                                    "reference": saved.reference,
                                    "channel": channel,
                                    "language": language,
                                    "callback_requested": bool(info.get("callback_requested")),
                                    "callback_phone": info.get("callback_phone"),
                                    "urgency": info.get("urgency") or "MEDIUM",
                                },
                            )
                            if info.get("telephone"):
                                await enqueue_notification(
                                    kind="SMS_TICKET_REFERENCE",
                                    ticket_id=saved.id,
                                    conversation_id=conversation_uuid,
                                    payload={
                                        "phone": info["telephone"],
                                        "reference": saved.reference,
                                    },
                                )
                        except Exception as exc:
                            logger.error(
                                "notification_outbox_enqueue_failed",
                                conversation_id=conversation_id,
                                error=type(exc).__name__,
                            )
                break
            except SQLAlchemyError as exc:
                if attempt + 1 == _SAVE_ATTEMPTS:
                    logger.error(
                        "ticket_intake_save_failed",
                        conversation_id=conversation_id,
                        finalize=finalize,
                        error=type(exc).__name__,
                    )
                    raise
                await asyncio.sleep(0.05 * (2**attempt))

        logger.info(
            "ticket_intake_saved",
            conversation_id=conversation_id,
            finalize=finalize,
            fields=sorted(key for key, value in info.items() if value),
        )
        return saved


@lru_cache(maxsize=1)
def get_ticket_intake() -> TicketIntakeService:
    return TicketIntakeService()
