from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.exceptions import NotFoundError
from app.db.repositories.attachment_repo import AttachmentRepository
from app.db.repositories.audit_repo import AuditRepository
from app.db.repositories.ticket_repo import TicketRepository
from app.db.session import get_db
from app.models.db.user import User
from app.models.schemas.attachment import AttachmentSchema
from app.routers.attachments import to_schema
from app.routers.dependencies import get_current_user
from app.services import attachment_service as svc

router = APIRouter(prefix="/admin", tags=["admin-attachments"])


@router.get(
    "/tickets/{ticket_id}/attachments",
    response_model=list[AttachmentSchema],
)
async def list_ticket_attachments(
    ticket_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[AttachmentSchema]:
    try:
        ticket = await TicketRepository(db).get_by_id(ticket_id)
    except NotFoundError:
        raise HTTPException(status_code=404) from None
    if ticket.conversation_id is None:
        return []
    rows = await AttachmentRepository(db).list_for_conversation(
        ticket.conversation_id
    )
    return [to_schema(row) for row in rows]


@router.get("/attachments/{attachment_id}/download")
async def download_attachment(
    attachment_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> FileResponse:
    row = await AttachmentRepository(db).get(attachment_id)
    if row is None:
        raise HTTPException(status_code=404)
    path = Path(row.storage_path)
    if not svc.is_inside_storage(path) or not path.is_file():
        raise HTTPException(status_code=404)
    await AuditRepository(db).write(
        audit.build_event(
            event_type="ATTACHMENT_DOWNLOADED",
            actor_type="AGENT_HUMAIN",
            actor_id=str(current_user.id),
            action="download_attachment",
            resource=f"attachment:{attachment_id}",
            result="SUCCESS",
            ip_address=request.client.host if request.client else "unknown",
            conversation_id=row.conversation_id,
            details={"name": row.original_name, "mime_type": row.mime_type},
        )
    )
    await db.commit()
    return FileResponse(
        path,
        media_type=row.mime_type,
        filename=row.original_name,
        content_disposition_type="attachment",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
