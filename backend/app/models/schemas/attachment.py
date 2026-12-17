from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class AttachmentSchema(BaseModel):
    id: UUID
    name: str
    mime_type: str
    size_bytes: int
    created_at: datetime
