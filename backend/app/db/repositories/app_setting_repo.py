from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.db.app_setting import AppSetting


class AppSettingRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_value(self, key: str) -> str | None:
        setting = await self.db.get(AppSetting, key)
        return setting.value if setting is not None else None

    async def set_value(self, key: str, value: str) -> None:
        setting = await self.db.get(AppSetting, key)
        if setting is None:
            self.db.add(AppSetting(setting_key=key, value=value))
        else:
            setting.value = value
        await self.db.flush()
