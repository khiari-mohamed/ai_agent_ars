import json
from datetime import datetime
from uuid import UUID

from app.core.audit import audit
from app.core.security import sign_audit_event


def test_build_event_uses_datetime_and_signs_its_isoformat() -> None:
    event = audit.build_event(
        event_type="TEST",
        actor_type="SYSTEM",
        actor_id="test",
        action="test",
        resource="test",
        result="SUCCESS",
        ip_address="127.0.0.1",
        details={"key": "value"},
    )

    assert isinstance(event["id"], UUID)
    assert isinstance(event["timestamp"], datetime)
    expected_signature = sign_audit_event(
        str(event["id"]),
        event["timestamp"].isoformat(),
        event["event_type"],
        json.dumps(event["details"], default=str),
        actor_type=event["actor_type"],
        actor_id=event["actor_id"],
        action=event["action"],
        resource=event["resource"],
        result=event["result"],
        ip_address=event["ip_address"],
        conversation_id=(
            str(event["conversation_id"])
            if event["conversation_id"] is not None
            else None
        ),
    )
    assert event["hmac_signature"] == expected_signature


def test_build_event_normalizes_conversation_ids_for_postgres_uuid_columns() -> None:
    conversation_id = UUID("bce0a2b3-ec77-44ab-baa3-11d22f017432")
    event = audit.build_event(
        event_type="TEST",
        actor_type="SYSTEM",
        actor_id="test",
        action="test",
        resource=f"conversation:{conversation_id}",
        result="SUCCESS",
        ip_address="127.0.0.1",
        conversation_id=str(conversation_id),
    )

    assert event["conversation_id"] == conversation_id
    assert isinstance(event["conversation_id"], UUID)
