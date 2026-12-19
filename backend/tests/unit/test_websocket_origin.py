from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from starlette.datastructures import Headers

from app.core.config import settings
from app.routers.chat_session import accept_websocket


@pytest.mark.asyncio
async def test_websocket_origin_must_match_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ALLOWED_ORIGINS", ["https://ars.example"])
    monkeypatch.setattr(
        "app.routers.chat_session.allow_websocket_connection",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        "app.routers.chat_session.acquire_conversation_slot",
        AsyncMock(return_value=("slot-1", True)),
    )
    accept = AsyncMock()
    close = AsyncMock()

    rejected = SimpleNamespace(
        headers=Headers({"origin": "https://attacker.example"}),
        client=SimpleNamespace(host="192.0.2.1"),
        accept=accept,
        close=close,
    )
    assert not await accept_websocket(rejected)  # type: ignore[arg-type]
    close.assert_awaited_once_with(code=1008)
    accept.assert_not_awaited()

    accepted = SimpleNamespace(
        headers=Headers({"origin": "https://ars.example"}),
        client=SimpleNamespace(host="192.0.2.1"),
        accept=accept,
        close=close,
        scope={},
    )
    assert await accept_websocket(accepted)  # type: ignore[arg-type]
    accept.assert_awaited_once()


@pytest.mark.asyncio
async def test_websocket_without_origin_is_allowed_for_non_browser_clients(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ALLOWED_ORIGINS", ["https://ars.example"])
    monkeypatch.setattr(
        "app.routers.chat_session.allow_websocket_connection",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        "app.routers.chat_session.acquire_conversation_slot",
        AsyncMock(return_value=("slot-1", True)),
    )
    accept = AsyncMock()
    websocket = SimpleNamespace(
        headers=Headers(),
        client=SimpleNamespace(host="192.0.2.1"),
        accept=accept,
        close=AsyncMock(),
        scope={},
    )

    assert await accept_websocket(websocket)  # type: ignore[arg-type]
    accept.assert_awaited_once()


@pytest.mark.asyncio
async def test_websocket_connection_limit_closes_excess_connections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ALLOWED_ORIGINS", ["https://ars.example"])
    monkeypatch.setattr(
        "app.routers.chat_session.allow_websocket_connection",
        AsyncMock(return_value=False),
    )
    close = AsyncMock()
    websocket = SimpleNamespace(
        headers=Headers({"origin": "https://ars.example"}),
        client=SimpleNamespace(host="192.0.2.1"),
        accept=AsyncMock(),
        close=close,
    )

    assert not await accept_websocket(websocket)  # type: ignore[arg-type]
    close.assert_awaited_once_with(code=1013)
    websocket.accept.assert_not_awaited()
