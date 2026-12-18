from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import ValidationError
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.exceptions import NotFoundError
from app.core.logging import get_logger
from app.db.repositories.audit_repo import AuditRepository
from app.db.repositories.conversation_repo import ConversationRepository
from app.db.session import get_db
from app.models.db.conversation import Conversation
from app.models.db.user import User
from app.models.schemas.conversation import (
    ConversationDetailSchema,
    ConversationListResponse,
    EmailDraftSchema,
)
from app.routers.dependencies import get_current_user, require_role
from app.services.email_service import (
    EmailDeliveryError,
    send_email,
    validate_recipients,
)

router = APIRouter(prefix="/admin/conversations", tags=["admin-conversations"])
logger = get_logger(__name__)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.get("", response_model=ConversationListResponse)
async def list_conversations(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    channel: str | None = Query(default=None),
    sentiment: str | None = Query(default=None, alias="sentiment"),
    search: str | None = Query(default=None, max_length=100),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> ConversationListResponse:
    repo = ConversationRepository(db)
    convs, total = await repo.list_paginated(
        page=page,
        limit=limit,
        status=status,
        channel=channel,
        sentiment_label=sentiment,
        search=search,
        date_from=date_from,
        date_to=date_to,
    )
    from app.models.schemas.conversation import ConversationListItemSchema
    return ConversationListResponse(
        items=[ConversationListItemSchema.model_validate(c) for c in convs],
        total=total,
        page=page,
        limit=limit,
    )


@router.get("/{conversation_id}", response_model=ConversationDetailSchema)
async def get_conversation(
    conversation_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ConversationDetailSchema:
    repo = ConversationRepository(db)
    try:
        conv = await repo.get_by_id(conversation_id, with_messages=True)
    except NotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "NOT_FOUND"},
        ) from None
    await AuditRepository(db).write(
        audit.build_event(
            event_type="CONVERSATION_DETAIL_VIEWED",
            actor_type="AGENT_HUMAIN",
            actor_id=str(current_user.id),
            action="view_conversation_detail",
            resource=f"conversation:{conversation_id}",
            result="SUCCESS",
            ip_address=_client_ip(request),
            conversation_id=conversation_id,
        )
    )
    await db.commit()
    return ConversationDetailSchema.model_validate(conv)


@router.post("/{conversation_id}/email/validate")
async def validate_email_draft(
    conversation_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("SUPERVISEUR", "ADMIN")),
) -> dict[str, str]:
    """Record a human's approval of the displayed email draft."""
    repo = ConversationRepository(db)
    try:
        conv = await repo.get_by_id(conversation_id, for_update=True)
    except NotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND) from None

    if not conv.email_draft:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"message": "Aucun email généré pour cette conversation"},
        )
    if conv.email_draft.get("sent_at"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": "Cet email a déjà été envoyé"},
        )
    try:
        draft = EmailDraftSchema.model_validate(conv.email_draft)
        validate_recipients(draft)
    except EmailDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": "Les destinataires ne sont pas autorisés par la configuration SMTP"},
        ) from exc
    except ValidationError as exc:
        logger.warning(
            "email_draft_validation_rejected",
            conversation_id=str(conversation_id),
            error=type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": "Le brouillon est invalide et ne peut pas être validé"},
        ) from exc

    email_draft = dict(conv.email_draft)
    email_draft["validated"] = True
    email_draft["validated_by"] = f"{current_user.prenom} {current_user.nom}"
    await db.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id)
        .values(email_draft=email_draft)
    )

    await AuditRepository(db).write(
        audit.build_event(
            event_type="EMAIL_VALIDATED",
            actor_type="AGENT_HUMAIN",
            actor_id=str(current_user.id),
            action="validate_email",
            resource=f"conversation:{conversation_id}",
            result="SUCCESS",
            ip_address=_client_ip(request),
            conversation_id=conversation_id,
        )
    )
    return {"status": "validated"}


@router.post("/{conversation_id}/email/send")
async def send_conversation_email(
    conversation_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("SUPERVISEUR", "ADMIN")),
) -> dict[str, str]:
    """Send the approved draft through the configured SMTP relay."""
    repo = ConversationRepository(db)
    try:
        conv = await repo.get_by_id(conversation_id, for_update=True)
    except NotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND) from None

    if not conv.email_draft:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"message": "Aucun email généré pour cette conversation"},
        )
    if conv.email_draft.get("sent_at"):
        return {"status": "already_sent"}
    if not conv.email_draft.get("validated"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": "Le brouillon doit être validé avant l'envoi"},
        )

    try:
        draft = EmailDraftSchema.model_validate(conv.email_draft)
        await send_email(draft)
    except (EmailDeliveryError, ValueError) as exc:
        logger.error(
            "email_send_failed",
            conversation_id=str(conversation_id),
            error=type(exc).__name__,
        )
        await AuditRepository(db).write(
            audit.build_event(
                event_type="EMAIL_SEND_FAILED",
                actor_type="AGENT_HUMAIN",
                actor_id=str(current_user.id),
                action="send_email",
                resource=f"conversation:{conversation_id}",
                result="FAILURE",
                ip_address=_client_ip(request),
                conversation_id=conversation_id,
                details={"error": type(exc).__name__},
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"message": "L'email n'a pas pu être envoyé"},
        ) from exc

    email_draft = dict(conv.email_draft)
    email_draft["sent_at"] = datetime.now(UTC).isoformat()
    await db.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id)
        .values(email_draft=email_draft)
    )
    await AuditRepository(db).write(
        audit.build_event(
            event_type="EMAIL_SENT",
            actor_type="AGENT_HUMAIN",
            actor_id=str(current_user.id),
            action="send_email",
            resource=f"conversation:{conversation_id}",
            result="SUCCESS",
            ip_address=_client_ip(request),
            conversation_id=conversation_id,
        )
    )
    return {"status": "sent"}
