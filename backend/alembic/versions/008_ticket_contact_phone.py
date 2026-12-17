"""Store caller phone number on tickets.

Revision ID: 008_ticket_contact_phone
Revises: 007_ticket_attachments
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "008_ticket_contact_phone"
down_revision = "007_ticket_attachments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tickets",
        sa.Column("assure_telephone", sa.String(length=21), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("tickets", "assure_telephone")
