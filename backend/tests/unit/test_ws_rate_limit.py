from __future__ import annotations

from typing import Any

import pytest

from app.core import cache
from app.core.config import settings


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, int] = {}
        self.expirations: dict[str, int] = {}

    async def set(self, key: str, value: str, *, ex: int, nx: bool) -> bool:
        if nx and key in self.values:
            return False
        self.values[key] = int(value)
        self.expirations[key] = ex
        return True

    async def incr(self, key: str) -> int:
        self.values[key] += 1
        return self.values[key]

    async def eval(
        self,
        _script: str,
        _numkeys: int,
        key: str,
        _ttl: str,
    ) -> int:
        if key not in self.values:
            self.values[key] = 0
            self.expirations[key] = int(_ttl)
        self.values[key] += 1
        return self.values[key]


@pytest.mark.asyncio
async def test_websocket_connection_limit_is_per_ip_and_has_a_fixed_expiry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis = FakeRedis()

    async def get_redis() -> Any:
        return redis

    monkeypatch.setattr(cache, "get_redis", get_redis)
    monkeypatch.setattr(settings, "WS_MAX_CONNECTIONS_PER_MINUTE", 2)

    assert await cache.allow_websocket_connection("192.0.2.10")
    assert await cache.allow_websocket_connection("192.0.2.10")
    assert not await cache.allow_websocket_connection("192.0.2.10")
    assert await cache.allow_websocket_connection("192.0.2.11")

    first_key = next(key for key in redis.values if key.startswith("rate:ws:"))
    assert "192.0.2.10" not in first_key
    assert redis.expirations[first_key] == 60
