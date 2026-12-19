from __future__ import annotations

import uuid
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import orjson
from fastapi import WebSocket, WebSocketDisconnect

from app.core.audit import audit
from app.core.cache import (
    acquire_conversation_slot,
    allow_websocket_connection,
)
from app.core.config import settings
from app.core.logging import get_logger
from app.core.metrics import conversation_persistence_failures, conversations_total
from app.core.privacy import redact_pii
from app.core.security import generate_session_id
from app.db.repositories.audit_repo import AuditRepository
from app.db.repositories.conversation_repo import ConversationRepository
from app.db.session import AsyncSessionLocal

logger = get_logger(__name__)
_DB_LANGUAGE = {"fr": "fr", "tn": "ar-TN"}


def client_ip(websocket: WebSocket) -> str:
    if websocket.client:
        return str(websocket.client.host)
    return "0.0.0.0"  # noqa: S104


async def accept_websocket(websocket: WebSocket) -> bool:
    origin = websocket.headers.get("origin")
    if origin is not None and origin not in settings.ALLOWED_ORIGINS:
        await websocket.close(code=1008)
        return False
    if not await allow_websocket_connection(client_ip(websocket)):
        await websocket.close(code=1013)
        return False
    slot_id, acquired = await acquire_conversation_slot()
    if not acquired:
        await websocket.close(code=1013)
        return False
    scope = getattr(websocket, "scope", None)
    if scope is not None:
        scope["conversation_slot_id"] = slot_id
    await websocket.accept()
    return True


async def _write_audit(**event: Any) -> None:
    try:
        async with AsyncSessionLocal() as db:
            await AuditRepository(db).write(audit.build_event(**event))
            await db.commit()
    except Exception as exc:
        conversation_persistence_failures.labels(operation="persist_turn").inc()
        logger.error("audit_write_failed", error=str(exc), event_type=event.get("event_type"))


@dataclass(slots=True)
class ConversationWebSocketSession:
    websocket: WebSocket | None
    session_id: str
    conversation_id: str
    ip_address: str

    @classmethod
    async def _start(
        cls, *, channel: str, action: str, ip_address: str
    ) -> tuple[str, str]:
        # Always generate the session id server-side to prevent session fixation.
        session_id = generate_session_id()
        async with AsyncSessionLocal() as db:
            conv = await ConversationRepository(db).create(session_id=session_id, channel=channel)
            conversation_id = str(conv.id)
            await db.commit()

        await _write_audit(
            event_type="CONVERSATION_STARTED",
            actor_type="ASSURE",
            actor_id=session_id,
            action=action,
            resource=f"conversation:{conversation_id}",
            result="SUCCESS",
            ip_address=ip_address,
            conversation_id=conversation_id,
        )
        conversations_total.labels(channel=channel).inc()
        return session_id, conversation_id

    @classmethod
    async def open(
        cls, websocket: WebSocket, *, channel: str, action: str
    ) -> ConversationWebSocketSession:
        ip_address = client_ip(websocket)
        session_id, conversation_id = await cls._start(
            channel=channel, action=action, ip_address=ip_address
        )
        return cls(websocket, session_id, conversation_id, ip_address)

    @classmethod
    async def open_detached(
        cls, *, channel: str, action: str, ip_address: str = "unknown"
    ) -> ConversationWebSocketSession:
        """Create a conversation without an associated WebSocket."""
        session_id, conversation_id = await cls._start(
            channel=channel, action=action, ip_address=ip_address
        )
        return cls(None, session_id, conversation_id, ip_address)

    async def send(self, event_type: str, data: dict[str, Any]) -> None:
        if self.websocket is None:
            return
        with suppress(WebSocketDisconnect, RuntimeError, OSError):
            payload = orjson.dumps({"type": event_type, "data": data}).decode()
            await self.websocket.send_text(payload)

    def message_payload(self, result: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(uuid.uuid4()),
            "conversationId": self.conversation_id,
            "role": "assistant",
            "content": result["text"],
            "ttsText": result["tts_text"],
            "language": result["language"],
            "ticketId": result.get("ticket_id"),
            "ticketCard": result.get("ticket_card"),
            "timestamp": datetime.now(UTC).isoformat(),
            "tokensUsed": None,
            "toolName": None,
        }

    async def send_reply(self, result: dict[str, Any]) -> None:
        await self.send("message", self.message_payload(result))
        await self.send("sentiment", result["sentiment"])

    async def persist_turn(self, user_text: str | None, result: dict[str, Any]) -> None:
        """A database hiccup must not interrupt a live conversation."""
        try:
            async with AsyncSessionLocal() as db:
                repo = ConversationRepository(db)
                conversation_id = uuid.UUID(self.conversation_id)
                if user_text is not None:
                    await repo.add_message(conversation_id, "user", redact_pii(user_text))
                await repo.add_message(conversation_id, "assistant", redact_pii(result["text"]))
                await repo.update_sentiment(
                    conversation_id, result["sentiment"]["score"], result["sentiment"]["label"]
                )
                await repo.update_language(conversation_id, _DB_LANGUAGE[result["language"]])
                await db.commit()
        except Exception as exc:
            logger.error(
                "persist_turn_failed",
                error=str(exc),
                conversation_id=self.conversation_id,
            )

    async def audit_close(self, *, action: str) -> None:
        await _write_audit(
            event_type="CONVERSATION_CLOSED",
            actor_type="SYSTEM",
            actor_id=self.session_id,
            action=action,
            resource=f"conversation:{self.conversation_id}",
            result="SUCCESS",
            ip_address=self.ip_address,
            conversation_id=self.conversation_id,
        )
