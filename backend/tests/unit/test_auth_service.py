from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
import pyotp
from starlette.requests import Request

from app.core.exceptions import AuthenticationError
from app.models.db.user import User
from app.models.schemas.user import AdminLoginSchema
from app.routers.admin_auth import login
from app.services.auth_service import AuthService


def test_totp_without_enrollment_is_rejected() -> None:
    user = User(totp_secret=None)

    assert not AuthService._verify_totp(user, "123456")


def test_totp_with_enrollment_accepts_current_code() -> None:
    secret = pyotp.random_base32()
    user = User(totp_secret=secret)

    assert AuthService._verify_totp(user, pyotp.TOTP(secret).now())


async def test_failed_login_commits_security_bookkeeping() -> None:
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/admin/auth/login",
            "headers": [(b"x-forwarded-for", b"203.0.113.8")],
            "query_string": b"",
            "server": ("test", 80),
            "client": ("127.0.0.1", 1234),
            "scheme": "http",
        }
    )
    db = AsyncMock()
    payload = AdminLoginSchema(
        email="agent@ars.tn",
        password="WrongPassword123!",
        totp_code="123456",
    )
    with (
        patch("app.routers.admin_auth.UserRepository"),
        patch("app.routers.admin_auth.AuthService") as auth_service,
        patch("app.routers.admin_auth.AuditRepository") as audit_repository,
        patch("app.routers.admin_auth.audit.build_event", return_value={}) as build_event,
        patch("app.routers.admin_auth.is_locked_out", new=AsyncMock(return_value=(False, 0))),
        patch("app.routers.admin_auth.increment_auth_attempts", new=AsyncMock()),
    ):
        auth_service.return_value.login = AsyncMock(
            side_effect=AuthenticationError("Identifiants invalides")
        )
        audit_repository.return_value.write = AsyncMock()
        try:
            await login(payload, request, db)
        except HTTPException as exc:
            assert exc.status_code == 401
        else:
            raise AssertionError("Invalid credentials should be rejected")

    db.commit.assert_awaited_once()
    audit_repository.return_value.write.assert_awaited_once()
    assert build_event.call_args.kwargs["ip_address"] == "127.0.0.1"
