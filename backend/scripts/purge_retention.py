"""Purge expired conversation data and orphan attachment files."""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, select, update

from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.db.session import AsyncSessionLocal, engine
from app.models.db.conversation import Conversation, Message
from app.models.db.ticket import Ticket
from app.models.db.ticket_attachment import TicketAttachment
from app.services import attachment_service

configure_logging()
logger = get_logger("purge_retention")


async def purge(
    conversation_days: int,
    *,
    dry_run: bool = False,
) -> tuple[int, int]:
    cutoff = datetime.now(UTC) - timedelta(days=conversation_days)
    removed_rows = 0
    removed_files = 0

    async with AsyncSessionLocal() as db:
        expired = (
            await db.execute(
                select(Conversation.id).where(
                    Conversation.status != "ACTIVE",
                    Conversation.ended_at.is_not(None),
                    Conversation.ended_at < cutoff,
                )
            )
        ).scalars().all()
        for conv_id in expired:
            attachments = (
                await db.execute(
                    select(TicketAttachment).where(
                        TicketAttachment.conversation_id == conv_id
                    )
                )
            ).scalars().all()
            if not dry_run:
                await db.execute(delete(Message).where(Message.conversation_id == conv_id))
                await db.execute(
                    update(Conversation)
                    .where(Conversation.id == conv_id)
                    .values(
                        assure_cin=None,
                        assure_nom=None,
                        assure_id=None,
                        summary=None,
                        email_draft=None,
                    )
                )
                await db.execute(
                    update(Ticket)
                    .where(Ticket.conversation_id == conv_id)
                    .values(
                        assure_cin=None,
                        assure_nom_complet=None,
                        assure_telephone=None,
                        matricule=None,
                        numero_bs=None,
                        intake={},
                        description="[Contenu anonymisé]",
                    )
                )
            removed_rows += 1
            for attachment in attachments:
                path = Path(attachment.storage_path)
                if attachment_service.is_inside_storage(path) and path.is_file():
                    if not dry_run:
                        await attachment_service.remove_file(path)
                        await db.execute(
                            delete(TicketAttachment).where(
                                TicketAttachment.id == attachment.id
                            )
                        )
                    removed_files += 1
        if not dry_run:
            await db.commit()
        else:
            await db.rollback()

    return removed_rows, removed_files


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply ARS retention and attachment cleanup")
    parser.add_argument("--conversation-days", type=int, default=settings.UPLOAD_RETENTION_DAYS)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    async def _main() -> int:
        try:
            conversations, files = await purge(
                args.conversation_days,
                dry_run=args.dry_run,
            )
            logger.info(
                "retention_purge_complete",
                conversations_anonymized=conversations,
                orphan_files_removed=files,
            )
            return 0
        finally:
            await engine.dispose()

    sys.exit(asyncio.run(_main()))


if __name__ == "__main__":
    main()
