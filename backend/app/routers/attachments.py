from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Header, HTTPException, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.db.repositories.attachment_repo import AttachmentRepository
from app.db.session import get_db
from app.models.db.ticket_attachment import TicketAttachment
from app.models.schemas.attachment import AttachmentSchema
from app.services import attachment_service as svc

router = APIRouter(prefix="/chat", tags=["chat-attachments"])
logger = get_logger(__name__)


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message},
    )


def to_schema(row: TicketAttachment) -> AttachmentSchema:
    return AttachmentSchema(
        id=row.id,
        name=row.original_name,
        mime_type=row.mime_type,
        size_bytes=row.size_bytes,
        created_at=row.created_at,
    )


def _require_token(conversation_id: uuid.UUID, token: str | None) -> None:
    if not svc.verify_upload_token(str(conversation_id), token):
        raise _error(
            status.HTTP_403_FORBIDDEN,
            "INVALID_TOKEN",
            "Envoi de document non autorisé",
        )


@router.post(
    "/{conversation_id}/attachments",
    response_model=AttachmentSchema,
    status_code=201,
)
async def upload_attachment(
    conversation_id: uuid.UUID,
    response: Response,
    file: UploadFile = File(...),
    x_upload_token: str | None = Header(default=None),
    content_length: int | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> AttachmentSchema:
    _require_token(conversation_id, x_upload_token)
    if svc.request_over_limit(content_length):
        raise _error(
            413,
            "FILE_TOO_LARGE",
            f"Fichier trop volumineux ({settings.UPLOAD_MAX_BYTES // 1_000_000} Mo maximum)",
        )
    if await svc.storage_usage_bytes() + settings.UPLOAD_MAX_BYTES > settings.UPLOAD_QUOTA_BYTES:
        raise _error(
            507,
            "STORAGE_QUOTA",
            "Quota de stockage des documents atteint",
        )

    try:
        data = await svc.read_limited(file, settings.UPLOAD_MAX_BYTES)
    except svc.UploadTooLarge:
        raise _error(
            413,
            "FILE_TOO_LARGE",
            f"Fichier trop volumineux ({settings.UPLOAD_MAX_BYTES // 1_000_000} Mo maximum)",
        ) from None
    if not data:
        raise _error(400, "EMPTY_FILE", "Le fichier est vide")

    detected = svc.detect_type(data)
    if detected is None:
        raise _error(
            415,
            "UNSUPPORTED_TYPE",
            "Format non accepté (PDF, JPG, PNG ou WebP)",
        )
    digest = svc.sha256_hex(data)

    repo = AttachmentRepository(db)
    conversation = await repo.lock_conversation(conversation_id)
    if conversation is None:
        raise _error(404, "NOT_FOUND", "Conversation introuvable")
    if conversation.status != "ACTIVE":
        raise _error(
            409,
            "CONVERSATION_CLOSED",
            "La conversation est terminée",
        )

    existing = await repo.find_by_hash(conversation_id, digest)
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return to_schema(existing)
    if await repo.count(conversation_id) >= settings.UPLOAD_MAX_FILES_PER_CONVERSATION:
        raise _error(
            409,
            "TOO_MANY_FILES",
            f"{settings.UPLOAD_MAX_FILES_PER_CONVERSATION} documents au maximum",
        )

    path: Path = svc.new_storage_path(conversation_id, detected.extension)
    await svc.write_file(path, data)
    try:
        row = await repo.add(
            conversation_id=conversation_id,
            original_name=svc.sanitize_filename(file.filename, detected.extension),
            mime_type=detected.mime,
            size_bytes=len(data),
            sha256=digest,
            storage_path=str(path),
        )
        await db.commit()
    except Exception:
        await svc.remove_file(path)
        raise

    logger.info(
        "attachment_uploaded",
        conversation_id=str(conversation_id),
        attachment_id=str(row.id),
        mime=detected.mime,
        size=len(data),
    )
    return to_schema(row)


@router.get(
    "/{conversation_id}/attachments",
    response_model=list[AttachmentSchema],
)
async def list_attachments(
    conversation_id: uuid.UUID,
    x_upload_token: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[AttachmentSchema]:
    _require_token(conversation_id, x_upload_token)
    rows = await AttachmentRepository(db).list_for_conversation(conversation_id)
    return [to_schema(row) for row in rows]


@router.delete(
    "/{conversation_id}/attachments/{attachment_id}",
    status_code=204,
)
async def delete_attachment(
    conversation_id: uuid.UUID,
    attachment_id: uuid.UUID,
    x_upload_token: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> Response:
    _require_token(conversation_id, x_upload_token)
    repo = AttachmentRepository(db)
    conversation = await repo.lock_conversation(conversation_id)
    if conversation is None or conversation.status != "ACTIVE":
        raise _error(
            409,
            "CONVERSATION_CLOSED",
            "La conversation est terminée",
        )
    row = await repo.get(attachment_id)
    if row is None or row.conversation_id != conversation_id:
        raise _error(404, "NOT_FOUND", "Document introuvable")
    path = Path(row.storage_path)
    await repo.delete(attachment_id)
    await db.commit()
    await svc.remove_file(path)
    return Response(status_code=204)
