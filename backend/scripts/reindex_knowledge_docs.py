"""Rebuild BGE-M3 knowledge vectors from preserved chunk text.

Run from backend/ after `alembic upgrade head`:
    python -m scripts.reindex_knowledge_docs

The migration keeps the old chunks in `knowledge_chunks_legacy` until an operator
chooses to remove that rollback copy. If no legacy chunks exist, docs with no
current chunks are indexed from their title and question fields.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import configure_logging, get_logger
from app.db.repositories.knowledge_repo import KnowledgeRepository
from app.db.session import AsyncSessionLocal, engine
from app.models.db.knowledge_doc import KnowledgeChunk, KnowledgeDoc
from app.services.embedding_service import get_embedding_service
from app.services.text_normalization import normalize_for_search

configure_logging()
logger = get_logger("reindex_knowledge_docs")


@dataclass(frozen=True, slots=True)
class ChunkSource:
    doc_id: UUID
    content: str
    chunk_index: int
    token_count: int | None


async def _load_sources(session: AsyncSession) -> tuple[list[ChunkSource], int, bool]:
    legacy_exists = (
        await session.execute(text("SELECT to_regclass('knowledge_chunks_legacy')"))
    ).scalar_one_or_none() is not None
    sources: list[ChunkSource] = []
    staged_doc_ids: set[UUID] = set()

    if legacy_exists:
        rows = await session.execute(
            text(
                "SELECT legacy.doc_id, legacy.content, legacy.chunk_index, "
                "legacy.token_count "
                "FROM knowledge_chunks_legacy AS legacy "
                "JOIN knowledge_docs AS doc ON doc.id = legacy.doc_id "
                "ORDER BY legacy.doc_id, legacy.chunk_index"
            )
        )
        for row in rows:
            sources.append(
                ChunkSource(
                    doc_id=row.doc_id,
                    content=row.content,
                    chunk_index=row.chunk_index,
                    token_count=row.token_count,
                )
            )
            staged_doc_ids.add(row.doc_id)

    missing_chunks = ~select(KnowledgeChunk.id).where(
        KnowledgeChunk.doc_id == KnowledgeDoc.id
    ).exists()
    documents = await session.execute(
        select(KnowledgeDoc.id, KnowledgeDoc.title, KnowledgeDoc.question).where(
            missing_chunks
        )
    )
    fallback_count = 0
    for row in documents:
        if row.id in staged_doc_ids:
            continue
        content = "\n".join(
            part for part in ((row.title or "").strip(), row.question.strip()) if part
        )
        if content:
            sources.append(
                ChunkSource(
                    doc_id=row.id,
                    content=content,
                    chunk_index=0,
                    token_count=len(content.split()),
                )
            )
            fallback_count += 1

    return sources, fallback_count, legacy_exists


async def run(*, batch_size: int, drop_legacy_backup: bool = False) -> int:
    embedder = get_embedding_service()
    await embedder.load()
    async with AsyncSessionLocal() as session:
        sources, fallback_count, legacy_exists = await _load_sources(session)
        if not sources:
            logger.warning(
                "no_knowledge_chunks_to_reindex",
                legacy_backup=legacy_exists,
                message=(
                    "If migration 003 previously deleted the knowledge base, "
                    "restore a pre-migration database dump or ingest the source JSONL."
                ),
            )
            return 0

        repository = KnowledgeRepository(session)
        completed = 0
        for start in range(0, len(sources), batch_size):
            batch = sources[start : start + batch_size]
            try:
                vectors = await embedder.embed_documents([item.content for item in batch])
                for item in batch:
                    await session.execute(
                        delete(KnowledgeChunk).where(
                            KnowledgeChunk.doc_id == item.doc_id,
                            KnowledgeChunk.chunk_index == item.chunk_index,
                        )
                    )
                for item, vector in zip(batch, vectors, strict=True):
                    await repository.add_chunk(
                        doc_id=item.doc_id,
                        content=item.content,
                        search_text=normalize_for_search(item.content),
                        embedding=vector,
                        embedding_model=embedder.model_name,
                        chunk_index=item.chunk_index,
                        token_count=item.token_count,
                    )
                await session.commit()
            except Exception:
                await session.rollback()
                logger.error("reindex_batch_failed", offset=start, exc_info=True)
                return 1
            completed += len(batch)
            logger.info("reindex_progress", completed=completed, total=len(sources))

    logger.info(
        "knowledge_reindex_complete",
        reindexed_chunks=completed,
        fallback_docs=fallback_count,
        legacy_backup_retained=legacy_exists,
    )
    if drop_legacy_backup and legacy_exists:
        async with AsyncSessionLocal() as session:
            await session.execute(text("DROP TABLE knowledge_chunks_legacy"))
            await session.commit()
        logger.info("knowledge_legacy_backup_dropped")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Re-embed preserved ARS knowledge documents")
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument(
        "--drop-legacy-backup",
        action="store_true",
        help="Drop the migration 003 rollback copy only after reindex verification",
    )
    args = parser.parse_args()
    if args.batch_size < 1:
        logger.error("invalid_batch_size")
        sys.exit(1)

    embedder = get_embedding_service()

    async def _main() -> int:
        try:
            return await run(
                batch_size=args.batch_size,
                drop_legacy_backup=args.drop_legacy_backup,
            )
        finally:
            embedder.close()
            await engine.dispose()

    sys.exit(asyncio.run(_main()))


if __name__ == "__main__":
    main()
