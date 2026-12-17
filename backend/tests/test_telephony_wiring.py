from __future__ import annotations

import asyncio

import pytest

from app.telephony.wiring import build_context


@pytest.mark.parametrize(
    ("finished", "ticket_done", "expected"),
    [(False, True, "close"), (False, False, "abandon"), (True, False, None)],
)
def test_call_end_closes_completed_ticket_or_abandons_draft(
    monkeypatch, finished: bool, ticket_done: bool, expected: str | None
) -> None:
    class Conversation:
        session_id = "session-id"
        conversation_id = "conversation-id"
        ip_address = "unknown"

        def __init__(self) -> None:
            self.audited = False

        async def persist_turn(self, user_text, result):
            return None

        async def audit_close(self, *, action):
            assert action == "close_phone_call"
            self.audited = True

    class Orchestrator:
        def __init__(self) -> None:
            self.closed = False
            self.abandoned = False

        async def close(self):
            self.closed = True

        async def abandon(self):
            self.abandoned = True

    conversation = Conversation()
    orchestrator = Orchestrator()

    async def open_detached(*, channel, action):
        assert (channel, action) == ("VOIP", "open_phone_call")
        return conversation

    monkeypatch.setattr(
        "app.telephony.wiring.ConversationWebSocketSession.open_detached",
        open_detached,
    )
    monkeypatch.setattr(
        "app.telephony.wiring.Orchestrator",
        lambda **kwargs: orchestrator,
    )

    async def exercise() -> None:
        context = await build_context("call-id", {"caller": "21612345678"})
        context.finished = finished
        context.ticket_done = ticket_done
        await context.on_end(context)

    asyncio.run(exercise())

    assert orchestrator.closed is (expected == "close")
    assert orchestrator.abandoned is (expected == "abandon")
    assert conversation.audited
