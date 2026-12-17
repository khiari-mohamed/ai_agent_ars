"""Asterisk AudioSocket protocol: [1B type][2B big-endian length][payload]."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable

log = logging.getLogger("telephony.audiosocket")

T_HANGUP = 0x00
T_UUID = 0x01
T_DTMF = 0x03
T_AUDIO = 0x10
T_ERROR = 0xFF


def encode_frame(kind: int, payload: bytes = b"") -> bytes:
    if len(payload) > 0xFFFF:
        raise ValueError("payload too large")
    return bytes([kind]) + len(payload).to_bytes(2, "big") + payload


async def read_frame(reader: asyncio.StreamReader) -> tuple[int, bytes]:
    hdr = await reader.readexactly(3)
    n = int.from_bytes(hdr[1:3], "big")
    payload = await reader.readexactly(n) if n else b""
    return hdr[0], payload


class AudioSocketConn:
    """One call. Audio in/out is 8 kHz slin16 mono."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, call_id: str):
        self.reader = reader
        self.writer = writer
        self.call_id = call_id
        self._wlock = asyncio.Lock()
        self.closed = False

    async def send_audio(self, pcm8: bytes) -> None:
        async with self._wlock:
            if self.closed:
                return
            self.writer.write(encode_frame(T_AUDIO, pcm8))
            await self.writer.drain()

    async def hangup(self) -> None:
        async with self._wlock:
            if self.closed:
                return
            try:
                self.writer.write(encode_frame(T_HANGUP))
                await self.writer.drain()
            except (ConnectionError, OSError) as exc:
                log.debug("could not send hangup for call %s: %s", self.call_id, exc)
        await self.close()

    async def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            self.writer.close()
            await self.writer.wait_closed()
        except (ConnectionError, OSError) as exc:
            log.debug("could not close AudioSocket for call %s: %s", self.call_id, exc)


ConnHandler = Callable[[AudioSocketConn], Awaitable[None]]


class AudioSocketServer:
    def __init__(
        self,
        handler: ConnHandler,
        host: str = "127.0.0.1",
        port: int = 9092,
        max_calls: int = 3,
    ):
        self.handler = handler
        self.host = host
        self.port = port
        self.max_calls = max_calls
        self.active: set[str] = set()
        self._connections: dict[str, AudioSocketConn] = {}
        self._server: asyncio.AbstractServer | None = None

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._on_conn, self.host, self.port)
        log.info(
            "AudioSocket listening on %s:%s (max_calls=%s)",
            self.host,
            self.port,
            self.max_calls,
        )

    async def stop(self) -> None:
        server = self._server
        if self._server:
            self._server.close()
            self._server = None
        if self._connections:
            await asyncio.gather(
                *(conn.hangup() for conn in list(self._connections.values())),
                return_exceptions=True,
            )
        if server:
            await server.wait_closed()

    async def _on_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        conn: AudioSocketConn | None = None
        try:
            kind, payload = await asyncio.wait_for(read_frame(reader), timeout=5)
            if kind != T_UUID or len(payload) != 16:
                log.warning("bad first frame kind=%s len=%s", kind, len(payload))
                writer.close()
                return
            call_id = str(uuid.UUID(bytes=payload))
            conn = AudioSocketConn(reader, writer, call_id)
            if len(self.active) >= self.max_calls:
                log.warning("call %s rejected: cap %s reached", call_id, self.max_calls)
                await conn.hangup()
                return
            self.active.add(call_id)
            self._connections[call_id] = conn
            log.info("call %s connected (active=%s)", call_id, len(self.active))
            await self.handler(conn)
        except (TimeoutError, asyncio.IncompleteReadError, ConnectionError):
            pass
        except Exception:  # noqa: BLE001
            log.exception("call handler crashed")
        finally:
            if conn:
                self.active.discard(conn.call_id)
                self._connections.pop(conn.call_id, None)
                await conn.close()
                log.info("call %s ended (active=%s)", conn.call_id, len(self.active))
