"""Standalone AudioSocket entrypoint.

Use TELEPHONY_MODE=echo for the lightweight transport test, or agent from a fully
configured backend runtime to run the real ARS STT/orchestrator/TTS pipeline.
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import AsyncIterator

import numpy as np

from app.telephony.audiosocket import AudioSocketConn, AudioSocketServer
from app.telephony.session import CallSession

log = logging.getLogger("telephony.run")


def _beep(sr: int = 16000, ms: int = 250, hz: int = 440) -> bytes:
    t = np.arange(int(sr * ms / 1000)) / sr
    return (0.3 * 32767 * np.sin(2 * np.pi * hz * t)).astype("<i2").tobytes()


class EchoHandler:
    def __init__(self) -> None:
        self.dtmf: dict[str, str] = {}

    async def greeting(self, call_id: str) -> AsyncIterator[bytes]:
        log.info("call %s: greeting", call_id)
        yield _beep()

    async def on_utterance(self, call_id: str, pcm16k: bytes) -> AsyncIterator[bytes]:
        log.info("call %s: utterance %.2fs", call_id, len(pcm16k) / 32000)
        for i in range(0, len(pcm16k), 6400):
            yield pcm16k[i : i + 6400]

    async def on_dtmf(self, call_id: str, digit: str) -> None:
        log.info("call %s: DTMF %s", call_id, digit)

    async def on_call_end(self, call_id: str) -> None:
        log.info("call %s: end", call_id)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    mode = os.getenv("TELEPHONY_MODE", "echo").lower()
    if mode == "echo":
        handler = EchoHandler()
        host = os.getenv("TELEPHONY_HOST", "127.0.0.1")
        port = int(os.getenv("TELEPHONY_PORT", "9092"))
        max_calls = int(os.getenv("TELEPHONY_MAX_CALLS", "3"))
    elif mode == "agent":
        from app.core.config import settings
        from app.telephony.wiring import create_phone_handler

        handler = create_phone_handler()
        host = settings.TELEPHONY_HOST
        port = settings.TELEPHONY_PORT
        max_calls = settings.TELEPHONY_MAX_CALLS
    else:
        raise ValueError(f"Unsupported TELEPHONY_MODE: {mode}")
    log.info("Starting AudioSocket handler mode=%s", mode)

    async def on_conn(conn: AudioSocketConn) -> None:
        await CallSession(conn, handler).run()

    server = AudioSocketServer(
        on_conn,
        host=host,
        port=port,
        max_calls=max_calls,
    )
    await server.start()
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
