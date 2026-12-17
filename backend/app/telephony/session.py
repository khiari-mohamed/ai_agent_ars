"""Per-call loop: endpointing, turn handling, paced playback, barge-in."""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from typing import Protocol

from app.telephony.audio import (
    FRAME_BYTES,
    FRAME_MS,
    Decimate2,
    Endpointer,
    upsample_8k_to_16k,
)
from app.telephony.audiosocket import (
    T_AUDIO,
    T_DTMF,
    T_ERROR,
    T_HANGUP,
    AudioSocketConn,
    read_frame,
)

log = logging.getLogger("telephony.session")


class CallHandler(Protocol):
    """Plug the agent pipeline in here. All audio is 16 kHz slin16 mono."""

    def greeting(self, call_id: str) -> AsyncIterator[bytes]: ...
    def on_utterance(self, call_id: str, pcm16k: bytes) -> AsyncIterator[bytes]: ...
    async def on_dtmf(self, call_id: str, digit: str) -> None: ...
    async def on_call_end(self, call_id: str) -> None: ...


class CallSession:
    BARGE_IN_FRAMES = 10       # 200 ms of speech over playback cancels it
    LEAD_S = 0.10              # send-ahead buffer while pacing

    def __init__(self, conn: AudioSocketConn, handler: CallHandler) -> None:
        self.conn = conn
        self.handler = handler
        self.call_id = conn.call_id
        self.ep = Endpointer()
        self._turn: asyncio.Task | None = None
        self._playing = False
        self._speech_over_play = 0
        self._t0 = 0.0
        self._frames_sent = 0

    # ---- playback -------------------------------------------------------
    async def _send_paced(self, frame: bytes) -> None:
        if self._frames_sent == 0:
            self._t0 = time.monotonic()
        target = self._t0 + self._frames_sent * FRAME_MS / 1000 - self.LEAD_S
        delay = target - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
        await self.conn.send_audio(frame)
        self._frames_sent += 1

    async def _play(self, chunks: AsyncIterator[bytes]) -> None:
        self._playing = True
        self._frames_sent = 0
        dec = Decimate2()
        buf = bytearray()
        try:
            async for chunk in chunks:
                buf += dec.process(chunk)
                while len(buf) >= FRAME_BYTES:
                    await self._send_paced(bytes(buf[:FRAME_BYTES]))
                    del buf[:FRAME_BYTES]
            if buf:
                buf += b"\x00" * (FRAME_BYTES - len(buf))
                await self._send_paced(bytes(buf))
        finally:
            self._playing = False
            self._speech_over_play = 0

    async def _run_turn(self, gen: AsyncIterator[bytes]) -> None:
        try:
            await self._play(gen)
            should_hangup = getattr(self.handler, "should_hangup", None)
            if should_hangup and should_hangup(self.call_id):
                await asyncio.sleep(1.0)
                await self.conn.hangup()
        except asyncio.CancelledError:
            log.info("call %s: playback cancelled (barge-in)", self.call_id)
            aclose = getattr(gen, "aclose", None)
            if aclose:
                await aclose()
            raise
        except Exception:  # noqa: BLE001
            log.exception("call %s: turn failed", self.call_id)

    def _start_turn(self, gen: AsyncIterator[bytes]) -> None:
        self._cancel_turn()
        self._turn = asyncio.create_task(self._run_turn(gen))

    def _cancel_turn(self) -> None:
        if self._turn and not self._turn.done():
            self._turn.cancel()
        self._turn = None

    # ---- main loop ------------------------------------------------------
    async def run(self) -> None:
        self._start_turn(self.handler.greeting(self.call_id))
        try:
            while True:
                kind, payload = await read_frame(self.conn.reader)
                if kind == T_HANGUP:
                    break
                if kind == T_ERROR:
                    log.warning("call %s: asterisk error %r", self.call_id, payload)
                    break
                if kind == T_DTMF:
                    await self.handler.on_dtmf(self.call_id, payload.decode("ascii", "ignore"))
                    continue
                if kind != T_AUDIO:
                    continue
                for i in range(0, len(payload) - FRAME_BYTES + 1, FRAME_BYTES):
                    self._on_frame(payload[i:i + FRAME_BYTES])
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            self._cancel_turn()
            try:
                await self.handler.on_call_end(self.call_id)
            except Exception:  # noqa: BLE001
                log.exception("call %s: on_call_end failed", self.call_id)

    def _on_frame(self, frame: bytes) -> None:
        for ev, data in self.ep.feed(frame):
            if ev == "start":
                self._speech_over_play = 0
            elif ev == "end" and data:
                pcm16k = upsample_8k_to_16k(data)
                self._start_turn(self.handler.on_utterance(self.call_id, pcm16k))
        # barge-in: sustained speech while the bot is talking
        if self._playing and self.ep._speaking:
            self._speech_over_play += 1
            if self._speech_over_play >= self.BARGE_IN_FRAMES:
                self._cancel_turn()
                self._playing = False
