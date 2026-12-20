"""Add a monotonic audit sequence for deterministic chaining."""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "014_audit_sequence"
down_revision = "013_notification_outbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE IF NOT EXISTS audit_event_seq")
    op.add_column(
        "audit_events",
        sa.Column("seq", sa.BigInteger(), nullable=True),
    )
    op.execute("ALTER TABLE audit_events DISABLE TRIGGER audit_events_no_update")
    op.execute("DROP RULE audit_no_update ON audit_events")
    op.execute(
        "WITH ordered AS ("
        "SELECT id, nextval('audit_event_seq') AS seq "
        "FROM audit_events ORDER BY timestamp ASC, id ASC"
        ") "
        "UPDATE audit_events e SET seq=ordered.seq "
        "FROM ordered WHERE e.id=ordered.id"
    )
    op.execute(
        "CREATE RULE audit_no_update AS "
        "ON UPDATE TO audit_events DO INSTEAD NOTHING"
    )
    op.execute("ALTER TABLE audit_events ENABLE TRIGGER audit_events_no_update")
    op.alter_column("audit_events", "seq", nullable=False)
    op.create_unique_constraint(
        "uq_audit_events_seq",
        "audit_events",
        ["seq"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_audit_events_seq", "audit_events", type_="unique")
    op.drop_column("audit_events", "seq")
    op.execute("DROP SEQUENCE IF EXISTS audit_event_seq")
