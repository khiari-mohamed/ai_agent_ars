from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.db.repositories.app_setting_repo import AppSettingRepository
from app.db.repositories.audit_repo import AuditRepository
from app.db.session import get_db
from app.models.db.user import User
from app.models.schemas.settings import AdminSettingsSchema, AdminSettingsUpdateSchema
from app.routers.dependencies import require_role
from app.services.darija_script import (
    DARIJA_SCRIPT_SETTING_KEY,
    DEFAULT_SCRIPT,
    TUNISIAN_NORMALIZER_SETTING_KEY,
    parse_darija_script,
)

router = APIRouter(prefix="/admin/settings", tags=["admin-settings"])


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "0.0.0.0"  # noqa: S104


@router.get("", response_model=AdminSettingsSchema)
async def get_admin_settings(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("SUPERVISEUR", "ADMIN")),
) -> AdminSettingsSchema:
    repository = AppSettingRepository(db)
    value = await repository.get_value(DARIJA_SCRIPT_SETTING_KEY)
    normalizer_value = await repository.get_value(TUNISIAN_NORMALIZER_SETTING_KEY)
    if normalizer_value not in (None, "true", "false"):
        raise ValueError(f"Unknown Tunisian normalizer setting: {normalizer_value!r}")
    script = DEFAULT_SCRIPT if value is None else parse_darija_script(value)
    return AdminSettingsSchema(
        darija_script=script,
        tunisian_normalizer_enabled=normalizer_value == "true",
    )


@router.put("", response_model=AdminSettingsSchema)
async def update_admin_settings(
    payload: AdminSettingsUpdateSchema,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("ADMIN")),
) -> AdminSettingsSchema:
    repository = AppSettingRepository(db)
    previous_value = await repository.get_value(DARIJA_SCRIPT_SETTING_KEY)
    previous_normalizer_value = await repository.get_value(TUNISIAN_NORMALIZER_SETTING_KEY)
    if previous_normalizer_value not in (None, "true", "false"):
        raise ValueError(f"Unknown Tunisian normalizer setting: {previous_normalizer_value!r}")
    previous_script = (
        DEFAULT_SCRIPT if previous_value is None else parse_darija_script(previous_value)
    )
    previous_normalizer_enabled = previous_normalizer_value == "true"
    await repository.set_value(DARIJA_SCRIPT_SETTING_KEY, payload.darija_script)
    await repository.set_value(
        TUNISIAN_NORMALIZER_SETTING_KEY,
        "true" if payload.tunisian_normalizer_enabled else "false",
    )

    if (
        previous_script != payload.darija_script
        or previous_normalizer_enabled != payload.tunisian_normalizer_enabled
    ):
        await AuditRepository(db).write(
            audit.build_event(
                event_type="SETTING_UPDATED",
                actor_type="AGENT_HUMAIN",
                actor_id=str(current_user.id),
                action="update_setting",
                resource="darija_settings",
                result="SUCCESS",
                ip_address=_client_ip(request),
                details={
                    "previous_value": {
                        "darija_script": previous_script,
                        "tunisian_normalizer_enabled": previous_normalizer_enabled,
                    },
                    "new_value": {
                        "darija_script": payload.darija_script,
                        "tunisian_normalizer_enabled": payload.tunisian_normalizer_enabled,
                    },
                },
            )
        )

    return AdminSettingsSchema(
        darija_script=payload.darija_script,
        tunisian_normalizer_enabled=payload.tunisian_normalizer_enabled,
    )
