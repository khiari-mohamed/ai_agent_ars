"""Prevent reuse of an already accepted TOTP step."""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "011_admin_totp_replay"
down_revision = "010_audit_append_only_trigger"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("last_totp_step", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "last_totp_step")
