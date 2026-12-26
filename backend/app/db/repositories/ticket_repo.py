from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.db.ticket import Ticket, format_reference

_SUBJECT_MAX = 200
_INFO_TO_COLUMN = {
    "societe": "societe",
    "adherent_nom": "assure_nom_complet",
    "cin": "assure_cin",
    "telephone": "assure_telephone",
    "matricule": "matricule",
    "numero_bs": "numero_bs",
    "callback_phone": "callback_phone",
    "urgency": "urgency",
    "callback_requested": "callback_requested",
    "callback_status": "callback_status",
}


@dataclass(frozen=True, slots=True)
class SavedTicket:
    id: uuid.UUID
    reference: str
    status: str


def _subject_from(objet: str) -> str:
    normalized = " ".join(objet.split())
    if len(normalized) <= _SUBJECT_MAX:
        return normalized
    return normalized[: _SUBJECT_MAX - 1].rstrip() + "…"


def columns_from_info(info: Mapping[str, Any]) -> dict[str, Any]:
    """Only supplied caller values update columns; partial updates keep prior values."""
    columns = {
        column: info[key]
        for key, column in _INFO_TO_COLUMN.items()
        if info.get(key)
    }
    objet = info.get("objet")
    if objet:
        columns["description"] = objet
        columns["subject"] = _subject_from(objet)
    extra = info.get("extra")
    if extra:
        columns["intake"] = dict(extra)
    return columns


class TicketRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def upsert_for_conversation(
        self,
        conversation_id: uuid.UUID,
        info: Mapping[str, Any],
        *,
        channel: str,
        language: str,
        finalize: bool = False,
    ) -> SavedTicket | None:
        """Create or update one conversation draft; finalized tickets remain immutable."""
        columns = columns_from_info(info)
        status = "NOUVEAU" if finalize else "BROUILLON"
        insert_values: dict[str, Any] = {
            "id": uuid.uuid4(),
            "conversation_id": conversation_id,
            "category": "RECLAMATION",
            "priority": "MEDIUM",
            "status": status,
            "channel": channel,
            "language": language,
            **columns,
        }
        update_values: dict[str, Any] = {
            "channel": channel,
            "language": language,
            "updated_at": func.now(),
            **columns,
        }
        if finalize:
            update_values["status"] = "NOUVEAU"
        if columns.get("urgency") == "URGENT":
            insert_values["priority"] = "HIGH"
            update_values["priority"] = "HIGH"

        statement = (
            pg_insert(Ticket)
            .values(**insert_values)
            .on_conflict_do_update(
                index_elements=[Ticket.conversation_id],
                index_where=Ticket.conversation_id.is_not(None),
                set_=update_values,
                where=Ticket.status == "BROUILLON",
            )
            .returning(Ticket.id, Ticket.number, Ticket.status)
        )
        row = (await self.db.execute(statement)).first()
        if row is None:
            row = (
                await self.db.execute(
                    select(Ticket.id, Ticket.number, Ticket.status).where(
                        Ticket.conversation_id == conversation_id
                    )
                )
            ).first()
        if row is None:
            return None
        return SavedTicket(
            id=row.id,
            reference=format_reference(row.number),
            status=row.status,
        )

    async def get_by_id(self, ticket_id: uuid.UUID) -> Ticket:
        result = await self.db.execute(select(Ticket).where(Ticket.id == ticket_id))
        ticket = result.scalar_one_or_none()
        if ticket is None:
            raise NotFoundError("Ticket")
        return ticket

    async def list_paginated(
        self,
        page: int = 1,
        limit: int = 25,
        status: str | None = None,
        priority: str | None = None,
        category: str | None = None,
        search: str | None = None,
        callback_status: str | None = None,
    ) -> tuple[list[Ticket], int]:
        statement = select(Ticket)
        count_statement = select(func.count()).select_from(Ticket)

        filters = []
        if status:
            filters.append(Ticket.status == status)
        if priority:
            filters.append(Ticket.priority == priority)
        if category:
            filters.append(Ticket.category == category)
        if search:
            like = f"%{search}%"
            filters.append(
                or_(
                    Ticket.subject.ilike(like),
                    Ticket.assure_cin.ilike(like),
                    Ticket.assure_nom_complet.ilike(like),
                    Ticket.assure_telephone.ilike(like),
                    Ticket.societe.ilike(like),
                    Ticket.matricule.ilike(like),
                    Ticket.numero_bs.ilike(like),
                )
            )
        if callback_status:
            filters.append(Ticket.callback_status == callback_status)

        if filters:
            combined = and_(*filters)
            statement = statement.where(combined)
            count_statement = count_statement.where(combined)

        total_result = await self.db.execute(count_statement)
        total: int = total_result.scalar_one()

        statement = (
            statement.order_by(Ticket.created_at.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        result = await self.db.execute(statement)
        return list(result.scalars().all()), total

    async def update(self, ticket_id: uuid.UUID, data: dict[str, Any]) -> Ticket:
        await self.db.execute(update(Ticket).where(Ticket.id == ticket_id).values(**data))
        return await self.get_by_id(ticket_id)

    async def count_open(self) -> int:
        result = await self.db.execute(
            select(func.count())
            .select_from(Ticket)
            .where(
                Ticket.status.in_(
                    ["BROUILLON", "NOUVEAU", "EN_COURS", "EN_ATTENTE_VALIDATION"]
                )
            )
        )
        return result.scalar_one()
