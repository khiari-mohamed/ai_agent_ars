from __future__ import annotations

import hmac
import json
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import sign_audit_event
from app.models.db.audit_event import AuditEvent


class AuditRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def write(self, event_data: dict[str, Any]) -> AuditEvent:
        """Append-only write. DB rules prevent UPDATE/DELETE."""
        previous_signature = None
        seq: int | None = None
        if hasattr(self.db, "execute"):
            try:
                sequence_available = (
                    await self.db.execute(
                        text("SELECT to_regclass('audit_event_seq')")
                    )
                ).scalar_one_or_none()
                if sequence_available:
                    await self.db.execute(
                        text("SELECT pg_advisory_xact_lock(610918202, 1)")
                    )
                    previous = await self.db.execute(
                        select(AuditEvent.seq, AuditEvent.hmac_signature)
                        .order_by(AuditEvent.seq.desc())
                        .limit(1)
                    )
                    previous_row = previous.first()
                    previous_signature = previous_row.hmac_signature if previous_row else None
                    seq_result = await self.db.execute(
                        text("SELECT nextval('audit_event_seq')")
                    )
                    seq = int(seq_result.scalar_one())
                else:
                    previous = await self.db.execute(
                        select(AuditEvent.hmac_signature)
                        .order_by(AuditEvent.timestamp.desc(), AuditEvent.id.desc())
                        .limit(1)
                    )
                    previous_signature = previous.scalar_one_or_none()
            except Exception:
                previous_signature = None
                seq = None
        event_data = dict(event_data)
        event_data["seq"] = seq
        event_data["hmac_signature"] = sign_audit_event(
            str(event_data["id"]),
            event_data["timestamp"].isoformat(),
            event_data["event_type"],
            json.dumps(event_data.get("details") or {}, default=str),
            actor_type=event_data["actor_type"],
            actor_id=event_data["actor_id"],
            action=event_data["action"],
            resource=event_data["resource"],
            result=event_data["result"],
            ip_address=event_data["ip_address"],
            conversation_id=(
                str(event_data["conversation_id"])
                if event_data.get("conversation_id") is not None
                else None
            ),
            previous_signature=previous_signature,
            seq=seq,
        )
        event = AuditEvent(**event_data)
        self.db.add(event)
        await self.db.flush()
        return event

    async def list_paginated(
        self,
        page: int = 1,
        limit: int = 30,
        event_type: str | None = None,
    ) -> tuple[list[AuditEvent], int]:
        stmt = select(AuditEvent)
        count_stmt = select(func.count()).select_from(AuditEvent)

        if event_type:
            stmt = stmt.where(AuditEvent.event_type == event_type)
            count_stmt = count_stmt.where(AuditEvent.event_type == event_type)

        total_result = await self.db.execute(count_stmt)
        total: int = total_result.scalar_one()

        stmt = stmt.order_by(AuditEvent.timestamp.desc()).offset((page - 1) * limit).limit(limit)
        result = await self.db.execute(stmt)
        return list(result.scalars().all()), total

    async def chain_epoch_start(self) -> int:
        """First `seq` that belongs to the strict, chained format (migration 015).

        Rows before it were signed with older formats (no chain or no seq) and cannot
        be verified as a chain; they stay readable but are reported as legacy.
        """
        available = (
            await self.db.execute(text("SELECT to_regclass('audit_chain_epoch')"))
        ).scalar_one_or_none()
        if not available:
            return 1
        value = (
            await self.db.execute(text("SELECT first_seq FROM audit_chain_epoch WHERE id = 1"))
        ).scalar_one_or_none()
        return int(value) if value else 1

    async def verify_chain_report(self, limit: int = 1000) -> dict[str, Any]:
        """Verify the most recent `limit` chained rows.

        The window is seeded with the signature of the row just before it, so a
        partial window verifies exactly like the full chain. Returns
        {valid, checked, first_invalid_seq, legacy_rows}.
        """
        epoch_start = await self.chain_epoch_start()
        max_seq = (
            await self.db.execute(select(func.max(AuditEvent.seq)))
        ).scalar_one_or_none()
        if max_seq is None:
            return {"valid": True, "checked": 0, "first_invalid_seq": None, "legacy_rows": 0}
        legacy_rows = int(
            (
                await self.db.execute(
                    select(func.count()).select_from(AuditEvent).where(AuditEvent.seq < epoch_start)
                )
            ).scalar_one()
        )
        start_seq = max(epoch_start, int(max_seq) - max(limit, 1) + 1)
        previous: str | None = (
            await self.db.execute(
                select(AuditEvent.hmac_signature)
                .where(AuditEvent.seq < start_seq)
                .order_by(AuditEvent.seq.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        result = await self.db.execute(
            select(AuditEvent).where(AuditEvent.seq >= start_seq).order_by(AuditEvent.seq.asc())
        )
        checked = 0
        for event in result.scalars().all():
            details = json.dumps(event.details or {}, default=str)
            expected = sign_audit_event(
                str(event.id),
                event.timestamp.isoformat(),
                event.event_type,
                details,
                actor_type=event.actor_type,
                actor_id=event.actor_id,
                action=event.action,
                resource=event.resource,
                result=event.result,
                ip_address=event.ip_address,
                conversation_id=str(event.conversation_id) if event.conversation_id else None,
                previous_signature=previous,
                seq=event.seq,
            )
            # `seq` may have gaps (a rolled-back transaction consumes a value); a deleted or
            # altered row is detected because the next row signs the previous signature.
            if not hmac.compare_digest(expected, event.hmac_signature):
                return {
                    "valid": False,
                    "checked": checked,
                    "first_invalid_seq": int(event.seq) if event.seq is not None else None,
                    "legacy_rows": legacy_rows,
                }
            previous = event.hmac_signature
            checked += 1
        return {
            "valid": True,
            "checked": checked,
            "first_invalid_seq": None,
            "legacy_rows": legacy_rows,
        }

    async def verify_chain(self, limit: int = 1000) -> bool:
        return bool((await self.verify_chain_report(limit))["valid"])
