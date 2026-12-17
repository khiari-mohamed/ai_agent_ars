from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.telephony.meta import CallMetaRegistry, call_meta


def test_call_meta_is_shared_once_through_redis(monkeypatch) -> None:
    class FakeRedis:
        def __init__(self) -> None:
            self.values: dict[str, str] = {}

        async def setex(self, key: str, ttl: int, value: str) -> None:
            assert ttl == 120
            self.values[key] = value

        async def eval(self, script: str, numkeys: int, key: str) -> str | None:
            assert numkeys == 1
            return self.values.pop(key, None)

    redis = FakeRedis()

    async def get_redis() -> FakeRedis:
        return redis

    monkeypatch.setattr("app.telephony.meta.get_redis", get_redis)
    registry = CallMetaRegistry()

    async def exercise() -> None:
        await registry.put("call-1", {"caller": "+21670123456"})
        assert await registry.pop("call-1") == {"caller": "+21670123456"}
        assert await registry.pop("call-1") == {}

    asyncio.run(exercise())


def test_call_meta_endpoint_authenticates_and_validates_call_id(monkeypatch) -> None:
    stored: dict[str, object] = {}

    async def put(call_id: str, meta: dict[str, object]) -> None:
        stored["call_id"] = call_id
        stored["meta"] = meta

    monkeypatch.setattr(settings, "TELEPHONY_META_KEY", "a" * 32)
    monkeypatch.setattr("app.telephony.meta.registry.put", put)

    async def exercise() -> None:
        response = await call_meta(
            uuid="c2e9c292-2f0b-45d7-b5b9-65453b6e1110",
            caller="+21670123456",
            dnid="36200201",
            key="a" * 32,
        )
        assert response.status_code == 204
        assert stored == {
            "call_id": "c2e9c292-2f0b-45d7-b5b9-65453b6e1110",
            "meta": {"caller": "+21670123456", "dnid": "36200201"},
        }

        with pytest.raises(HTTPException) as exc_info:
            await call_meta(
                uuid="not-a-uuid",
                caller="",
                dnid="",
                key="wrong",
            )
        assert exc_info.value.status_code == 401
        with pytest.raises(HTTPException) as exc_info:
            await call_meta(
                uuid="not-a-uuid",
                caller="",
                dnid="",
                key="a" * 32,
            )
        assert exc_info.value.status_code == 422

    asyncio.run(exercise())
