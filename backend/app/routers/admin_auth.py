from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.cache import (
    clear_auth_attempts,
    increment_auth_attempts,
    is_locked_out,
)
from app.core.exceptions import AuthenticationError, AuthLockoutError
from app.db.repositories.audit_repo import AuditRepository
from app.db.repositories.user_repo import UserRepository
from app.db.session import get_db
from app.models.schemas.user import AdminLoginSchema, AdminTokenResponse
from app.services.auth_service import AuthService

router = APIRouter(prefix="/admin/auth", tags=["admin-auth"])


@router.post("/login", response_model=AdminTokenResponse)
async def login(
    payload: AdminLoginSchema,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AdminTokenResponse:
    ip = request.client.host if request.client else "unknown"
    user_repo = UserRepository(db)
    audit_repo = AuditRepository(db)
    service = AuthService(user_repo)
    attempt_key = f"admin-ip:{ip}"
    account_key = f"admin-account:{payload.email.lower()}"

    try:
        ip_locked, ip_remaining = await is_locked_out(attempt_key)
        account_locked, account_remaining = await is_locked_out(account_key)
        locked = ip_locked or account_locked
        remaining = account_remaining if account_locked else ip_remaining
        if locked:
            raise AuthLockoutError(remaining)
        result = await service.login(payload.email, payload.password, payload.totp_code, ip)
        await clear_auth_attempts(attempt_key)
        await clear_auth_attempts(account_key)
        await audit_repo.write(audit.build_event(
            event_type="ADMIN_LOGIN",
            actor_type="AGENT_HUMAIN",
            actor_id=str(result.user.id),
            action="admin_login",
            resource="admin_auth",
            result="SUCCESS",
            ip_address=ip,
        ))
        return result
    except AuthLockoutError as exc:
        await increment_auth_attempts(attempt_key)
        await increment_auth_attempts(account_key)
        await audit_repo.write(audit.build_event(
            event_type="AUTH_LOCKOUT",
            actor_type="AGENT_HUMAIN",
            actor_id=payload.email,
            action="admin_login",
            resource="admin_auth",
            result="FAILURE",
            ip_address=ip,
        ))
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail={"code": "AUTH_LOCKOUT", "message": exc.message},
        ) from exc
    except AuthenticationError as exc:
        await increment_auth_attempts(attempt_key)
        await increment_auth_attempts(account_key)
        await audit_repo.write(audit.build_event(
            event_type="AUTH_FAILURE",
            actor_type="AGENT_HUMAIN",
            actor_id=payload.email,
            action="admin_login",
            resource="admin_auth",
            result="FAILURE",
            ip_address=ip,
        ))
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "AUTH_ERROR", "message": exc.message},
        ) from exc
