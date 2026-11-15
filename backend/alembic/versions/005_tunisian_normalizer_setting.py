"""Add an opt-in Tunisian text normalizer setting.

Revision ID: 005_tunisian_normalizer_setting
Revises: 004_darija_script_setting
Create Date: 2026-11-13
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "005_tunisian_normalizer_setting"
down_revision = "004_darija_script_setting"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "INSERT INTO app_settings (setting_key, value) "
            "VALUES ('tunisian_normalizer_enabled', 'false')"
        )
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "DELETE FROM app_settings WHERE setting_key = 'tunisian_normalizer_enabled'"
        )
    )
