"""Store conversation-scoped ticket attachments.

Revision ID: 007_ticket_attachments
Revises: 006_ticket_intake_fields
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "007_ticket_attachments"
down_revision = "006_ticket_intake_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ticket_attachments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "conversation_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("original_name", sa.String(length=160), nullable=False),
        sa.Column("mime_type", sa.String(length=60), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_path", sa.String(length=500), nullable=False),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "conversation_id",
            "sha256",
            name="uq_ticket_attachments_conversation_sha256",
        ),
    )
    op.create_index(
        "ix_ticket_attachments_conversation_id",
        "ticket_attachments",
        ["conversation_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_ticket_attachments_conversation_id",
        table_name="ticket_attachments",
    )
    op.drop_table("ticket_attachments")
