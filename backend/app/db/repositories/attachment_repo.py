from __future__ import annotations

import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.db.conversation import Conversation
from app.models.db.ticket_attachment import TicketAttachment


class AttachmentRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def lock_conversation(
        self,
        conversation_id: uuid.UUID,
    ) -> Conversation | None:
        result = await self.db.execute(
            select(Conversation)
            .where(Conversation.id == conversation_id)
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def count(self, conversation_id: uuid.UUID) -> int:
        result = await self.db.execute(
            select(func.count())
            .select_from(TicketAttachment)
            .where(TicketAttachment.conversation_id == conversation_id)
        )
        return result.scalar_one()

    async def find_by_hash(
        self,
        conversation_id: uuid.UUID,
        sha256: str,
    ) -> TicketAttachment | None:
        result = await self.db.execute(
            select(TicketAttachment).where(
                TicketAttachment.conversation_id == conversation_id,
                TicketAttachment.sha256 == sha256,
            )
        )
        return result.scalar_one_or_none()

    async def add(
        self,
        *,
        conversation_id: uuid.UUID,
        original_name: str,
        mime_type: str,
        size_bytes: int,
        sha256: str,
        storage_path: str,
    ) -> TicketAttachment:
        row = TicketAttachment(
            conversation_id=conversation_id,
            original_name=original_name,
            mime_type=mime_type,
            size_bytes=size_bytes,
            sha256=sha256,
            storage_path=storage_path,
        )
        self.db.add(row)
        await self.db.flush()
        await self.db.refresh(row)
        return row

    async def get(
        self,
        attachment_id: uuid.UUID,
    ) -> TicketAttachment | None:
        result = await self.db.execute(
            select(TicketAttachment).where(TicketAttachment.id == attachment_id)
        )
        return result.scalar_one_or_none()

    async def list_for_conversation(
        self,
        conversation_id: uuid.UUID,
    ) -> list[TicketAttachment]:
        result = await self.db.execute(
            select(TicketAttachment)
            .where(TicketAttachment.conversation_id == conversation_id)
            .order_by(TicketAttachment.created_at)
        )
        return list(result.scalars().all())

    async def delete(self, attachment_id: uuid.UUID) -> None:
        await self.db.execute(
            delete(TicketAttachment).where(TicketAttachment.id == attachment_id)
        )
