from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient, Response

from app.db.session import get_db
from app.main import app
from app.routers.dependencies import get_current_user


async def _request_as(role: str, method: str, path: str) -> Response:
    previous_overrides = app.dependency_overrides.copy()

    async def override_db() -> AsyncGenerator[object, None]:
        yield object()

    async def override_user() -> SimpleNamespace:
        return SimpleNamespace(
            id=uuid.uuid4(),
            role=role,
            active=True,
            prenom="Test",
            nom="User",
        )

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            return await client.request(method, path)
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


@pytest.mark.asyncio
async def test_user_listing_is_admin_only() -> None:
    response = await _request_as("AGENT", "GET", "/api/admin/users")

    assert response.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["validate", "send"])
async def test_email_actions_require_supervisor_or_admin(action: str) -> None:
    conversation_id = uuid.uuid4()
    response = await _request_as(
        "AGENT",
        "POST",
        f"/api/admin/conversations/{conversation_id}/email/{action}",
    )

    assert response.status_code == 403
