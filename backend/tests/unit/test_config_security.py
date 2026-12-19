from __future__ import annotations

import pytest

from app.core.config import settings


def _set_production_integrations(monkeypatch: pytest.MonkeyPatch) -> None:
    values = {
        "APP_ENV": "production",
        "APP_DEBUG": False,
        "APP_SECRET_KEY": "a" * 48,
        "JWT_SECRET_KEY": "b" * 48,
        "LLM_PRIMARY": "claude",
        "LLM_FALLBACK": "none",
        "ANTHROPIC_API_KEY": "anthropic-live-key",
        "REDIS_PASSWORD": "redis-production-secret",
        "DIGIHEALTH_CLIENT_ID": "digi-client",
        "DIGIHEALTH_CLIENT_SECRET": "digi-secret",
        "DIGIHEALTH_BASE_URL": "https://digihealth.example/api",
        "CRM_API_KEY": "crm-live-key",
        "CRM_BASE_URL": "https://crm.example/api",
        "SMS_GATEWAY_API_KEY": "sms-live-key",
        "SMS_GATEWAY_URL": "https://sms.example/send",
        "TELEPHONY_ENABLED": False,
        "TELEPHONY_META_KEY": "",
    }
    for name, value in values.items():
        monkeypatch.setattr(settings, name, value)


def test_non_development_does_not_require_obsolete_digihealth_or_sms(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_production_integrations(monkeypatch)
    monkeypatch.setattr(settings, "DIGIHEALTH_CLIENT_ID", "")
    monkeypatch.setattr(settings, "DIGIHEALTH_CLIENT_SECRET", "")
    monkeypatch.setattr(settings, "DIGIHEALTH_BASE_URL", "https://mock.digihealth.local/v1")
    monkeypatch.setattr(settings, "SMS_GATEWAY_API_KEY", "")
    monkeypatch.setattr(settings, "SMS_GATEWAY_URL", "https://mock.sms.local/send")
    monkeypatch.setattr(settings, "CRM_API_KEY", "")

    assert settings._check_production_secrets() is settings


def test_non_development_rejects_debug_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_production_integrations(monkeypatch)
    monkeypatch.setattr(settings, "APP_DEBUG", True)

    with pytest.raises(ValueError, match="APP_DEBUG"):
        settings._check_production_secrets()


def test_non_development_rejects_wildcard_origins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_production_integrations(monkeypatch)
    monkeypatch.setattr(settings, "ALLOWED_ORIGINS", ["*"])

    with pytest.raises(ValueError, match="ALLOWED_ORIGINS"):
        settings._check_production_secrets()


def test_valid_non_development_configuration_passes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_production_integrations(monkeypatch)

    assert settings._check_production_secrets() is settings
