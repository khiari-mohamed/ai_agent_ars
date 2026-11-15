from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

DarijaScriptSetting = Literal["arabizi", "arabic"]


class AdminSettingsSchema(BaseModel):
    darija_script: DarijaScriptSetting
    tunisian_normalizer_enabled: bool = False


class AdminSettingsUpdateSchema(BaseModel):
    darija_script: DarijaScriptSetting
    tunisian_normalizer_enabled: bool = False
