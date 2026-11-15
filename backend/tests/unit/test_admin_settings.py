from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.db.session import get_db
from app.main import app
from app.models.db.app_setting import AppSetting
from app.models.db.audit_event import AuditEvent
from app.routers.dependencies import get_current_user


class MemoryDatabase:
    def __init__(self) -> None:
        self.settings: dict[str, AppSetting] = {}
        self.added: list[Any] = []

    async def get(self, model: type[Any], key: str) -> AppSetting | None:
        if model is AppSetting:
            return self.settings.get(key)
        return None

    def add(self, instance: Any) -> None:
        self.added.append(instance)
        if isinstance(instance, AppSetting):
            self.settings[instance.setting_key] = instance

    async def flush(self) -> None:
        return None


async def request_as(role: str, method: str, json: dict[str, Any] | None = None):
    db = MemoryDatabase()
    previous_overrides = app.dependency_overrides.copy()

    async def override_db():
        yield db

    async def override_user():
        return SimpleNamespace(id="user-1", role=role, active=True)

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.request(
                method,
                "/api/admin/settings",
                headers={"Authorization": "Bearer test-token"},
                json=json,
            )
        return response, db
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


@pytest.mark.asyncio
async def test_settings_endpoint_defaults_to_arabizi() -> None:
    response, _ = await request_as("SUPERVISEUR", "GET")

    assert response.status_code == 200
    assert response.json() == {
        "darija_script": "arabizi",
        "tunisian_normalizer_enabled": False,
    }


@pytest.mark.asyncio
async def test_agent_cannot_read_admin_settings() -> None:
    response, _ = await request_as("AGENT", "GET")

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_admin_setting_change_is_persisted_and_audited() -> None:
    response, db = await request_as(
        "ADMIN",
        "PUT",
        json={"darija_script": "arabic", "tunisian_normalizer_enabled": True},
    )

    assert response.status_code == 200
    assert response.json() == {
        "darija_script": "arabic",
        "tunisian_normalizer_enabled": True,
    }
    assert db.settings["darija_script"].value == "arabic"
    assert db.settings["tunisian_normalizer_enabled"].value == "true"
    event = next(item for item in db.added if isinstance(item, AuditEvent))
    assert event.event_type == "SETTING_UPDATED"
    assert event.details == {
        "previous_value": {
            "darija_script": "arabizi",
            "tunisian_normalizer_enabled": False,
        },
        "new_value": {
            "darija_script": "arabic",
            "tunisian_normalizer_enabled": True,
        },
    }
    assert isinstance(event.timestamp, datetime)


@pytest.mark.asyncio
async def test_supervisor_cannot_change_script() -> None:
    response, db = await request_as(
        "SUPERVISEUR",
        "PUT",
        json={"darija_script": "arabic", "tunisian_normalizer_enabled": True},
    )

    assert response.status_code == 403
    assert db.settings == {}
    assert not any(isinstance(item, AuditEvent) for item in db.added)
