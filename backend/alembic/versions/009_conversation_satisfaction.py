"""Store explicit post-conversation satisfaction ratings."""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "009_conversation_satisfaction"
down_revision = "008_ticket_contact_phone"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column("satisfaction_score", sa.Integer(), nullable=True),
    )
    op.create_check_constraint(
        "ck_conversations_satisfaction_score_range",
        "conversations",
        "satisfaction_score IS NULL OR satisfaction_score BETWEEN 1 AND 5",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_conversations_satisfaction_score_range",
        "conversations",
        type_="check",
    )
    op.drop_column("conversations", "satisfaction_score")
