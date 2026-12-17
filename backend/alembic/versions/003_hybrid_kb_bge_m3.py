"""Knowledge base for BGE-M3 (1024 dims) with hybrid search (pgvector + pg_trgm).

Existing knowledge documents and their original chunks are preserved. The old
1536-dimension chunks are copied to `knowledge_chunks_legacy` for re-embedding
and rollback; run `python -m scripts.reindex_knowledge_docs` after upgrading.

Revision ID: 003_hybrid_kb_bge_m3
Revises: 002_pgvector_knowledge_base
Create Date: 2026-11-05
"""
from __future__ import annotations

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "003_hybrid_kb_bge_m3"
down_revision = "002_pgvector_knowledge_base"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    # Keep the original text and vectors until the new index has been rebuilt.
    op.execute("DROP INDEX IF EXISTS knowledge_chunks_embedding_idx")
    op.execute(
        "CREATE TABLE knowledge_chunks_legacy AS "
        "SELECT id, doc_id, chunk_index, content, embedding, token_count, created_at "
        "FROM knowledge_chunks"
    )
    op.drop_table("knowledge_chunks")

    # ── knowledge_docs ────────────────────────────────────────────────────────
    op.add_column("knowledge_docs", sa.Column("row_no", sa.Integer(), nullable=True))
    op.add_column("knowledge_docs", sa.Column("title", sa.Text(), nullable=True))
    op.add_column("knowledge_docs", sa.Column("response_title", sa.Text(), nullable=True))
    op.add_column("knowledge_docs", sa.Column("content_hash", sa.String(64), nullable=True))
    op.add_column("knowledge_docs", sa.Column("ingest_hash", sa.String(64), nullable=True))
    op.add_column(
        "knowledge_docs",
        sa.Column("has_audio", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "knowledge_docs",
        sa.Column("no_response", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    op.create_check_constraint(
        "ck_knowledge_docs_language",
        "knowledge_docs",
        "language IS NULL OR language IN ('fr', 'tn')",
    )
    op.drop_index("ix_knowledge_docs_external_id", table_name="knowledge_docs")
    op.create_index(
        "ix_knowledge_docs_external_id", "knowledge_docs", ["external_id"], unique=True
    )
    op.create_index("ix_knowledge_docs_row_no", "knowledge_docs", ["row_no"])
    op.create_index("ix_knowledge_docs_language", "knowledge_docs", ["language"])
    op.create_index("ix_knowledge_docs_content_hash", "knowledge_docs", ["content_hash"])

    # Recreate the chunks table with the new vector dimension and search fields.
    op.create_table(
        "knowledge_chunks",
        sa.Column(
            "id",
            UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "doc_id",
            UUID(as_uuid=True),
            sa.ForeignKey("knowledge_docs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chunk_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("search_text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(1024), nullable=False),
        sa.Column("embedding_model", sa.String(64), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_knowledge_chunks_doc_id", "knowledge_chunks", ["doc_id"])
    op.execute(
        "CREATE INDEX ix_knowledge_chunks_search_text_trgm "
        "ON knowledge_chunks USING gin (search_text gin_trgm_ops)"
    )
    op.execute(
        "CREATE INDEX ix_knowledge_chunks_embedding_hnsw "
        "ON knowledge_chunks USING hnsw (embedding vector_cosine_ops) "
        "WITH (m = 16, ef_construction = 64)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_knowledge_chunks_embedding_hnsw")
    op.execute("DROP INDEX IF EXISTS ix_knowledge_chunks_search_text_trgm")
    op.drop_table("knowledge_chunks")

    # Restore the original 1536-dimension chunks from the retained migration copy.
    op.create_table(
        "knowledge_chunks",
        sa.Column(
            "id",
            UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "doc_id",
            UUID(as_uuid=True),
            sa.ForeignKey("knowledge_docs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chunk_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(1536), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.execute(
        "INSERT INTO knowledge_chunks "
        "(id, doc_id, chunk_index, content, embedding, token_count, created_at) "
        "SELECT id, doc_id, chunk_index, content, embedding, token_count, created_at "
        "FROM knowledge_chunks_legacy"
    )
    op.drop_table("knowledge_chunks_legacy")
    op.create_index("ix_knowledge_chunks_doc_id", "knowledge_chunks", ["doc_id"])

    op.drop_index("ix_knowledge_docs_content_hash", table_name="knowledge_docs")
    op.drop_index("ix_knowledge_docs_language", table_name="knowledge_docs")
    op.drop_index("ix_knowledge_docs_row_no", table_name="knowledge_docs")
    op.drop_index("ix_knowledge_docs_external_id", table_name="knowledge_docs")
    op.create_index("ix_knowledge_docs_external_id", "knowledge_docs", ["external_id"])
    op.drop_constraint("ck_knowledge_docs_language", "knowledge_docs", type_="check")

    for column in (
        "no_response",
        "has_audio",
        "ingest_hash",
        "content_hash",
        "response_title",
        "title",
        "row_no",
    ):
        op.drop_column("knowledge_docs", column)

    op.execute(
        "CREATE INDEX knowledge_chunks_embedding_idx "
        "ON knowledge_chunks USING ivfflat (embedding vector_cosine_ops) "
        "WITH (lists = 100)"
    )
    # pg_trgm is left installed on purpose (other objects may depend on it).
