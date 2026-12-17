from __future__ import annotations

import asyncio

from app.routers.chat_session import ConversationWebSocketSession


def test_detached_conversation_has_no_socket_and_skips_send(monkeypatch) -> None:
    async def start(cls, *, channel, action, ip_address):
        assert (channel, action, ip_address) == ("VOIP", "open_phone_call", "unknown")
        return "session-id", "conversation-id"

    monkeypatch.setattr(
        ConversationWebSocketSession,
        "_start",
        classmethod(start),
    )

    async def exercise() -> None:
        session = await ConversationWebSocketSession.open_detached(
            channel="VOIP",
            action="open_phone_call",
        )
        assert session.websocket is None
        assert session.session_id == "session-id"
        await session.send("message", {"text": "ignored"})

    asyncio.run(exercise())
