"""Persist the Tunisian Darija writing script setting.

Revision ID: 004_darija_script_setting
Revises: 003_hybrid_kb_bge_m3
Create Date: 2026-11-13
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "004_darija_script_setting"
down_revision = "003_hybrid_kb_bge_m3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_settings",
        sa.Column("setting_key", sa.String(length=100), primary_key=True),
        sa.Column("value", sa.String(length=255), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.execute(
        sa.text(
            "INSERT INTO app_settings (setting_key, value) "
            "VALUES ('darija_script', 'arabizi')"
        )
    )


def downgrade() -> None:
    op.drop_table("app_settings")
