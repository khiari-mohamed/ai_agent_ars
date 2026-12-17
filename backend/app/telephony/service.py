from __future__ import annotations

import ipaddress

from app.core.cache import get_redis
from app.core.config import settings
from app.core.logging import get_logger
from app.services.stt_service import get_stt_service
from app.telephony.audiosocket import AudioSocketConn, AudioSocketServer
from app.telephony.handler import PhoneCallHandler
from app.telephony.session import CallSession
from app.telephony.wiring import build_context, phone_split, phone_synth

logger = get_logger(__name__)


async def start_telephony() -> AudioSocketServer | None:
    if not settings.TELEPHONY_ENABLED:
        logger.info("telephony_disabled")
        return None
    if len(settings.TELEPHONY_META_KEY) < 32:
        raise RuntimeError("TELEPHONY_META_KEY must contain at least 32 characters")
    if settings.is_production:
        try:
            host_ip = ipaddress.ip_address(settings.TELEPHONY_HOST)
        except ValueError:
            if settings.TELEPHONY_HOST.lower() != "localhost":
                raise RuntimeError(
                    "TELEPHONY_HOST must be a private IP address or localhost in production"
                ) from None
        else:
            if host_ip.is_unspecified or not (host_ip.is_private or host_ip.is_loopback):
                raise RuntimeError(
                    "TELEPHONY_HOST must be a private IP address or localhost in production"
                )
    redis = await get_redis()
    await redis.ping()
    stt = get_stt_service()
    await stt.load()  # avoid a multi-second model load during the first call
    handler = PhoneCallHandler(
        context_factory=build_context,
        stt=stt,
        synth=phone_synth,
        split=phone_split,
    )

    async def on_conn(conn: AudioSocketConn) -> None:
        await CallSession(conn, handler).run()

    server = AudioSocketServer(
        on_conn,
        host=settings.TELEPHONY_HOST,
        port=settings.TELEPHONY_PORT,
        max_calls=settings.TELEPHONY_MAX_CALLS,
    )
    await server.start()
    logger.info(
        "telephony_started",
        host=settings.TELEPHONY_HOST,
        port=settings.TELEPHONY_PORT,
        max_calls=settings.TELEPHONY_MAX_CALLS,
    )
    return server


async def stop_telephony(server: AudioSocketServer | None) -> None:
    if server is not None:
        await server.stop()
