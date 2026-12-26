"""Verify the audit chain and exit non-zero on tampering.

Usage: python -m scripts.verify_audit_chain [--limit N]
Verifies the most recent N chained rows (default 1000); rows written before the
chain epoch (migration 015) are counted as legacy and not verified.
"""
from __future__ import annotations

import argparse
import asyncio
import sys

from app.core.logging import configure_logging, get_logger
from app.db.repositories.audit_repo import AuditRepository
from app.db.session import AsyncSessionLocal, engine

configure_logging()
logger = get_logger("verify_audit_chain")


async def main_async(limit: int = 1000) -> int:
    async with AsyncSessionLocal() as db:
        report = await AuditRepository(db).verify_chain_report(limit=limit)
    await engine.dispose()
    if report["valid"]:
        logger.info(
            "audit_chain_valid",
            rows_checked=report["checked"],
            legacy_rows_not_verified=report["legacy_rows"],
        )
        return 0
    logger.error(
        "audit_chain_invalid",
        first_invalid_seq=report["first_invalid_seq"],
        rows_checked_before_failure=report["checked"],
    )
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=1000)
    args = parser.parse_args()
    sys.exit(asyncio.run(main_async(limit=args.limit)))


if __name__ == "__main__":
    main()
