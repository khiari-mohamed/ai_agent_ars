from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.db.base import Base


class Ticket(Base):
    __tablename__ = "tickets"
    __table_args__ = (
        Index("ux_tickets_number", "number", unique=True),
        Index(
            "ux_tickets_conversation_id",
            "conversation_id",
            unique=True,
            postgresql_where=text("conversation_id IS NOT NULL"),
        ),
        Index("ix_tickets_matricule", "matricule"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    number: Mapped[int] = mapped_column(BigInteger, Identity(always=False), nullable=False)
    crm_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    assure_cin: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    assure_nom_complet: Mapped[str | None] = mapped_column(String(200), nullable=True)
    assure_telephone: Mapped[str | None] = mapped_column(String(21), nullable=True)
    societe: Mapped[str | None] = mapped_column(String(200), nullable=True)
    matricule: Mapped[str | None] = mapped_column(String(40), nullable=True)
    numero_bs: Mapped[str | None] = mapped_column(String(60), nullable=True)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    priority: Mapped[str] = mapped_column(String(10), nullable=False, default="MEDIUM")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="NOUVEAU")
    subject: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    intake: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    channel: Mapped[str | None] = mapped_column(String(20), nullable=True)
    language: Mapped[str | None] = mapped_column(String(10), nullable=True)
    email_draft: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    callback_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    callback_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    callback_phone: Mapped[str | None] = mapped_column(String(21), nullable=True)
    urgency: Mapped[str] = mapped_column(String(10), nullable=False, default="MEDIUM")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    @property
    def reference(self) -> str:
        return format_reference(self.number)


def format_reference(number: int) -> str:
    return f"TKT-{number:06d}"
