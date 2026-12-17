from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.logging import get_logger
from app.db.repositories.audit_repo import AuditRepository
from app.db.repositories.conversation_repo import ConversationRepository
from app.db.session import get_db
from app.models.schemas.conversation import ConversationSatisfactionRequest
from app.services.attachment_service import verify_feedback_token

router = APIRouter(prefix="/chat", tags=["chat-feedback"])
logger = get_logger(__name__)


@router.post("/{conversation_id}/satisfaction", status_code=status.HTTP_201_CREATED)
async def submit_satisfaction(
    conversation_id: uuid.UUID,
    payload: ConversationSatisfactionRequest,
    request: Request,
    x_feedback_token: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    conversation_id_str = str(conversation_id)
    if not verify_feedback_token(conversation_id_str, x_feedback_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "INVALID_TOKEN", "message": "Évaluation non autorisée"},
        )

    repo = ConversationRepository(db)
    conversation = await repo.get_by_id(conversation_id)
    if conversation.status == "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "CONVERSATION_ACTIVE", "message": "La conversation est en cours"},
        )
    if not await repo.set_satisfaction(conversation_id, payload.score):
        await db.refresh(conversation, attribute_names=["satisfaction_score"])
        if conversation.satisfaction_score == payload.score:
            return {"score": payload.score}
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "FEEDBACK_ALREADY_SUBMITTED", "message": "Une évaluation a déjà été envoyée"},
        )

    await AuditRepository(db).write(
        audit.build_event(
            event_type="CONVERSATION_SATISFACTION_SUBMITTED",
            actor_type="ASSURE",
            actor_id=conversation.session_id,
            action="submit_satisfaction",
            resource=f"conversation:{conversation_id_str}",
            result="SUCCESS",
            ip_address=request.client.host if request.client else "unknown",
            conversation_id=conversation_id,
            details={"score": payload.score},
        )
    )
    await db.commit()
    logger.info(
        "conversation_satisfaction_submitted",
        conversation_id=conversation_id_str,
    )
    return {"score": payload.score}
