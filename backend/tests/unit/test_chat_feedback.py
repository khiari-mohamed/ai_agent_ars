from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.models.schemas.conversation import ConversationSatisfactionRequest
from app.routers import chat_feedback
from app.services import attachment_service


def _request() -> Request:
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/chat/test/satisfaction",
            "headers": [],
            "client": ("127.0.0.1", 12345),
            "server": ("test", 80),
            "scheme": "http",
            "query_string": b"",
            "http_version": "1.1",
        }
    )


def test_feedback_token_is_scoped_to_conversation_and_purpose(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(attachment_service.settings, "APP_SECRET_KEY", "unit-test-secret")
    token = attachment_service.make_feedback_token("conversation-1")

    assert attachment_service.verify_feedback_token("conversation-1", token)
    assert not attachment_service.verify_feedback_token("conversation-2", token)
    assert not attachment_service.verify_feedback_token("conversation-1", None)
    assert not attachment_service.verify_upload_token("conversation-1", token)


@pytest.mark.asyncio
async def test_feedback_submission_persists_and_audits_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conversation_id = uuid.uuid4()
    session_id = "session-1"
    audited: list[dict[str, Any]] = []
    committed = False

    class FakeConversationRepository:
        def __init__(self, _db: Any) -> None:
            self.conversation = SimpleNamespace(
                status="RESOLVED",
                session_id=session_id,
                satisfaction_score=None,
            )

        async def get_by_id(self, _conversation_id: uuid.UUID) -> Any:
            return self.conversation

        async def set_satisfaction(self, _conversation_id: uuid.UUID, score: int) -> bool:
            self.conversation.satisfaction_score = score
            return score == 4

    class FakeAuditRepository:
        def __init__(self, _db: Any) -> None:
            pass

        async def write(self, event: dict[str, Any]) -> None:
            audited.append(event)

    class FakeDatabase:
        async def commit(self) -> None:
            nonlocal committed
            committed = True

        async def refresh(self, instance: Any, attribute_names: list[str]) -> None:
            return None

    monkeypatch.setattr(chat_feedback, "ConversationRepository", FakeConversationRepository)
    monkeypatch.setattr(chat_feedback, "AuditRepository", FakeAuditRepository)
    monkeypatch.setattr(
        chat_feedback,
        "verify_feedback_token",
        lambda value, token: value == str(conversation_id) and token == "valid-token",
    )

    response = await chat_feedback.submit_satisfaction(
        conversation_id,
        ConversationSatisfactionRequest(score=4),
        _request(),
        "valid-token",
        FakeDatabase(),  # type: ignore[arg-type]
    )

    assert response == {"score": 4}
    assert committed
    assert len(audited) == 1
    assert audited[0]["event_type"] == "CONVERSATION_SATISFACTION_SUBMITTED"
    assert audited[0]["actor_id"] == session_id
    assert audited[0]["details"] == {"score": 4}


@pytest.mark.asyncio
async def test_feedback_rejects_active_or_already_rated_conversations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conversation_id = uuid.uuid4()
    conversation = SimpleNamespace(status="ACTIVE", session_id="session-1", satisfaction_score=None)
    audited: list[dict[str, Any]] = []

    class FakeConversationRepository:
        def __init__(self, _db: Any) -> None:
            pass

        async def get_by_id(self, _conversation_id: uuid.UUID) -> Any:
            return conversation

        async def set_satisfaction(self, _conversation_id: uuid.UUID, _score: int) -> bool:
            return False

    class FakeAuditRepository:
        def __init__(self, _db: Any) -> None:
            pass

        async def write(self, event: dict[str, Any]) -> None:
            audited.append(event)

    class FakeDatabase:
        async def refresh(
            self, _instance: Any, *, attribute_names: list[str]
        ) -> None:
            return None

    monkeypatch.setattr(chat_feedback, "ConversationRepository", FakeConversationRepository)
    monkeypatch.setattr(chat_feedback, "AuditRepository", FakeAuditRepository)
    monkeypatch.setattr(chat_feedback, "verify_feedback_token", lambda *_args: True)

    with pytest.raises(HTTPException) as active_error:
        await chat_feedback.submit_satisfaction(
            conversation_id,
            ConversationSatisfactionRequest(score=3),
            _request(),
            "valid-token",
            FakeDatabase(),  # type: ignore[arg-type]
        )
    assert active_error.value.status_code == 409
    assert audited == []

    conversation.status = "RESOLVED"
    conversation.satisfaction_score = 2
    duplicate_response = await chat_feedback.submit_satisfaction(
        conversation_id,
        ConversationSatisfactionRequest(score=2),
        _request(),
        "valid-token",
        FakeDatabase(),  # type: ignore[arg-type]
    )
    assert duplicate_response == {"score": 2}

    with pytest.raises(HTTPException) as duplicate_error:
        await chat_feedback.submit_satisfaction(
            conversation_id,
            ConversationSatisfactionRequest(score=3),
            _request(),
            "valid-token",
            FakeDatabase(),  # type: ignore[arg-type]
        )
    assert duplicate_error.value.status_code == 409
    assert audited == []


def test_feedback_score_must_be_between_one_and_five() -> None:
    with pytest.raises(ValueError):
        ConversationSatisfactionRequest(score=0)
    with pytest.raises(ValueError):
        ConversationSatisfactionRequest(score=6)
    with pytest.raises(ValueError):
        ConversationSatisfactionRequest(score=3.5)  # type: ignore[arg-type]
