"""Glue between a phone call and the existing agent stack."""

from __future__ import annotations

from typing import Any

from app.core.config import settings
from app.core.logging import get_logger
from app.routers.chat_session import ConversationWebSocketSession
from app.services.orchestrator import Orchestrator
from app.services.stt_service import get_stt_service
from app.services.tts_service import get_tts_service, split_for_tts
from app.telephony.handler import CallContext, PhoneCallHandler

logger = get_logger(__name__)


def create_phone_handler() -> PhoneCallHandler:
    return PhoneCallHandler(
        context_factory=build_context,
        stt=get_stt_service(),
        synth=phone_synth,
        split=phone_split,
    )


async def build_context(call_id: str, meta: dict[str, Any]) -> CallContext:
    session = await ConversationWebSocketSession.open_detached(
        channel="VOIP", action="open_phone_call"
    )
    orchestrator = Orchestrator(
        session_id=session.session_id,
        conversation_id=session.conversation_id,
        ip_address=session.ip_address,
        channel="VOIP",
        caller_phone=meta.get("caller") or None,
    )
    ctx = CallContext(
        orchestrator=orchestrator,
        persist_turn=session.persist_turn,
        meta=meta,
    )
    logger.info(
        "phone_call_opened",
        call_id=call_id,
        conversation_id=session.conversation_id,
        has_caller=bool(meta.get("caller")),
    )

    async def on_end(_ctx: CallContext) -> None:
        if not ctx.finished:
            try:
                # Caller hung up. A ticket already exists -> normal end, else abandoned
                # (abandon also flushes any unfinished ticket draft).
                if ctx.ticket_done:
                    await orchestrator.close()
                else:
                    await orchestrator.abandon()
            except Exception as exc:  # noqa: BLE001
                logger.error(
                    "phone_end_failed",
                    conversation_id=session.conversation_id,
                    error=str(exc),
                )
        await session.audit_close(action="close_phone_call")

    ctx.on_end = on_end
    return ctx


async def phone_synth(
    text: str, *, cache: bool, previous_text: str | None, next_text: str | None
) -> bytes:
    """ElevenLabs pcm_16000 = raw s16le mono 16 kHz."""
    return await get_tts_service().synthesize(
        text,
        cache=cache,
        previous_text=previous_text,
        next_text=next_text,
        output_format="pcm_16000",
    )


def phone_split(text: str) -> list[str]:
    return split_for_tts(text, pack_chars=settings.TTS_CHUNK_PACK_CHARS)
