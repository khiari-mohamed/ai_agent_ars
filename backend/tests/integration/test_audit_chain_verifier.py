"""Audit chain verification: a partial window must verify like the full chain."""
from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.db.repositories.audit_repo import AuditRepository


async def _write(repo: AuditRepository, index: int) -> None:
    await repo.write(
        audit.build_event(
            event_type="TEST",
            actor_type="SYSTEM",
            actor_id=str(index),
            action="a",
            resource="r",
            result="SUCCESS",
            ip_address="127.0.0.1",
        )
    )


@pytest.mark.asyncio
async def test_windowed_verification_matches_full_verification(db: AsyncSession) -> None:
    # The test schema is built from the models; Alembic creates this sequence in production.
    await db.execute(text("CREATE SEQUENCE IF NOT EXISTS audit_event_seq"))
    repo = AuditRepository(db)
    for index in range(12):
        await _write(repo, index)
    report = await repo.verify_chain_report(limit=1000)
    assert report["valid"] is True
    assert report["checked"] >= 12
    # A window smaller than the table must verify exactly like the full chain.
    for limit in (3, 5, 11):
        assert (await repo.verify_chain_report(limit=limit))["valid"] is True
