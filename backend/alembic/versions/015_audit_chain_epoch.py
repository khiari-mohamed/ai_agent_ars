"""Record where the strict audit chain starts, so verification never flags legacy rows."""
from __future__ import annotations

from alembic import op

revision = "015_audit_chain_epoch"
down_revision = "014_audit_sequence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE TABLE IF NOT EXISTS audit_chain_epoch ("
        "id smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1), "
        "first_seq bigint NOT NULL, "
        "created_at timestamptz NOT NULL DEFAULT now())"
    )
    # Every row that exists now was signed before this migration (older formats):
    # the strict chain starts right after the last of them.
    op.execute(
        "INSERT INTO audit_chain_epoch (id, first_seq) "
        "SELECT 1, COALESCE(MAX(seq), 0) + 1 FROM audit_events "
        "ON CONFLICT (id) DO NOTHING"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS audit_chain_epoch")
