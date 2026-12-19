"""Add callback queue and urgency fields to tickets."""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "012_human_callback_fields"
down_revision = "011_admin_totp_replay"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tickets",
        sa.Column("callback_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("tickets", sa.Column("callback_status", sa.String(30), nullable=True))
    op.add_column("tickets", sa.Column("callback_phone", sa.String(21), nullable=True))
    op.add_column(
        "tickets",
        sa.Column("urgency", sa.String(10), nullable=False, server_default="MEDIUM"),
    )
    op.create_index(
        "ix_tickets_callback_pending",
        "tickets",
        ["callback_status"],
    )


def downgrade() -> None:
    op.drop_index("ix_tickets_callback_pending", table_name="tickets")
    op.drop_column("tickets", "urgency")
    op.drop_column("tickets", "callback_phone")
    op.drop_column("tickets", "callback_status")
    op.drop_column("tickets", "callback_requested")
