from __future__ import annotations

from collections.abc import Callable

import pytest

from app.core.config import settings
from app.integrations.crm.client import get_crm_client
from app.integrations.digihealth.client import get_digihealth_client
from app.integrations.sms.client import get_sms_client


@pytest.mark.parametrize(
    ("factory", "credential_names"),
    [
        (get_crm_client, ("CRM_API_KEY",)),
        (get_digihealth_client, ("DIGIHEALTH_CLIENT_ID", "DIGIHEALTH_CLIENT_SECRET")),
        (get_sms_client, ("SMS_GATEWAY_API_KEY",)),
    ],
)
def test_missing_credentials_never_select_mock_outside_development(
    monkeypatch: pytest.MonkeyPatch,
    factory: Callable[[], object],
    credential_names: tuple[str, ...],
) -> None:
    monkeypatch.setattr(settings, "APP_ENV", "production")
    for name in credential_names:
        monkeypatch.setattr(settings, name, "")

    with pytest.raises(RuntimeError, match="configured outside development"):
        factory()


def test_placeholder_credentials_select_development_mock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "SMS_GATEWAY_API_KEY", "CHANGE_ME")

    assert type(get_sms_client()).__name__ == "SMSMockClient"
