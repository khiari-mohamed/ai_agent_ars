import json
from datetime import datetime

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

    assert isinstance(event["timestamp"], datetime)
    expected_signature = sign_audit_event(
        event["id"],
        event["timestamp"].isoformat(),
        event["event_type"],
        json.dumps(event["details"], default=str),
    )
    assert event["hmac_signature"] == expected_signature
