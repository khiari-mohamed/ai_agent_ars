from __future__ import annotations

import asyncio

import pytest

from app.core.config import settings
from app.telephony.service import start_telephony, stop_telephony


def test_telephony_does_not_start_unless_enabled(monkeypatch) -> None:
    monkeypatch.setattr(settings, "TELEPHONY_ENABLED", False)

    assert asyncio.run(start_telephony()) is None


def test_telephony_requires_a_strong_meta_key_when_enabled(monkeypatch) -> None:
    monkeypatch.setattr(settings, "TELEPHONY_ENABLED", True)
    monkeypatch.setattr(settings, "TELEPHONY_META_KEY", "short")

    with pytest.raises(RuntimeError, match="TELEPHONY_META_KEY"):
        asyncio.run(start_telephony())


def test_telephony_start_and_stop_use_configured_server(monkeypatch) -> None:
    class Redis:
        async def ping(self) -> bool:
            return True

    class STT:
        async def load(self) -> None:
            return None

    class Server:
        def __init__(self, handler, *, host, port, max_calls) -> None:
            self.handler = handler
            self.host = host
            self.port = port
            self.max_calls = max_calls
            self.stopped = False

        async def start(self) -> None:
            return None

        async def stop(self) -> None:
            self.stopped = True

    servers: list[Server] = []

    def make_server(handler, *, host, port, max_calls):
        server = Server(handler, host=host, port=port, max_calls=max_calls)
        servers.append(server)
        return server

    async def get_redis() -> Redis:
        return Redis()

    monkeypatch.setattr(settings, "TELEPHONY_ENABLED", True)
    monkeypatch.setattr(settings, "TELEPHONY_META_KEY", "x" * 32)
    monkeypatch.setattr(settings, "TELEPHONY_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "TELEPHONY_PORT", 19092)
    monkeypatch.setattr(settings, "TELEPHONY_MAX_CALLS", 1)
    monkeypatch.setattr("app.telephony.service.get_redis", get_redis)
    monkeypatch.setattr("app.telephony.service.get_stt_service", lambda: STT())
    monkeypatch.setattr("app.telephony.service.PhoneCallHandler", lambda **kwargs: object())
    monkeypatch.setattr("app.telephony.service.AudioSocketServer", make_server)

    async def exercise() -> None:
        server = await start_telephony()
        assert server is servers[0]
        assert (server.host, server.port, server.max_calls) == ("127.0.0.1", 19092, 1)
        await stop_telephony(server)
        assert server.stopped

    asyncio.run(exercise())


def test_production_rejects_public_audio_socket_bind(monkeypatch) -> None:
    monkeypatch.setattr(settings, "TELEPHONY_ENABLED", True)
    monkeypatch.setattr(settings, "TELEPHONY_META_KEY", "x" * 32)
    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "TELEPHONY_HOST", "8.8.8.8")

    with pytest.raises(RuntimeError, match="private IP"):
        asyncio.run(start_telephony())


def test_production_rejects_wildcard_audio_socket_bind(monkeypatch) -> None:
    monkeypatch.setattr(settings, "TELEPHONY_ENABLED", True)
    monkeypatch.setattr(settings, "TELEPHONY_META_KEY", "x" * 32)
    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "TELEPHONY_HOST", "0.0.0.0")

    with pytest.raises(RuntimeError, match="private IP"):
        asyncio.run(start_telephony())
