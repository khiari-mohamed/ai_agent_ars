"""Verify the latest audit chain and exit non-zero on tampering."""
from __future__ import annotations

import asyncio
import sys

from app.core.logging import configure_logging, get_logger
from app.db.repositories.audit_repo import AuditRepository
from app.db.session import AsyncSessionLocal, engine

configure_logging()
logger = get_logger("verify_audit_chain")


async def main_async(limit: int = 1000) -> int:
    async with AsyncSessionLocal() as db:
        valid = await AuditRepository(db).verify_chain(limit=limit)
    await engine.dispose()
    if valid:
        logger.info("audit_chain_valid", rows_checked=limit)
        return 0
    logger.error("audit_chain_invalid")
    return 1


def main() -> None:
    sys.exit(asyncio.run(main_async()))


if __name__ == "__main__":
    main()
