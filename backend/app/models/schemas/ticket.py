from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

TicketCategory = Literal["RECLAMATION", "INFORMATION", "ELIGIBILITE", "TECHNIQUE", "AUTRE"]
TicketPriority = Literal["LOW", "MEDIUM", "HIGH", "URGENT"]
TicketStatus = Literal[
    "BROUILLON",
    "NOUVEAU",
    "EN_COURS",
    "EN_ATTENTE_VALIDATION",
    "RESOLU",
    "FERME",
]


class TicketSchema(BaseModel):
    id: UUID
    reference: str
    crm_id: str | None = None
    conversation_id: UUID | None = None
    assure_cin: str | None = None
    assure_nom_complet: str | None = None
    assure_telephone: str | None = None
    societe: str | None = None
    matricule: str | None = None
    numero_bs: str | None = None
    category: TicketCategory
    priority: TicketPriority
    status: TicketStatus
    subject: str | None = None
    description: str | None = None
    intake: dict[str, Any] = Field(default_factory=dict)
    channel: str | None = None
    language: str | None = None
    email_draft: dict[str, Any] | None = None
    assigned_to: UUID | None = None
    callback_requested: bool = False
    callback_status: str | None = None
    callback_phone: str | None = None
    urgency: TicketPriority = "MEDIUM"
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TicketUpdateSchema(BaseModel):
    status: TicketStatus | None = None
    priority: TicketPriority | None = None
    assigned_to: UUID | None = None
    callback_status: Literal["PENDING", "IN_PROGRESS", "COMPLETED", "CANCELLED"] | None = None


class TicketListResponse(BaseModel):
    items: list[TicketSchema]
    total: int
    page: int
    limit: int
