"""Support durable, progressive agent ticket intake.

Revision ID: 006_ticket_intake_fields
Revises: 005_tunisian_normalizer_setting
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "006_ticket_intake_fields"
down_revision = "005_tunisian_normalizer_setting"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tickets",
        sa.Column("number", sa.BigInteger(), sa.Identity(always=False), nullable=False),
    )

    op.add_column("tickets", sa.Column("societe", sa.String(200), nullable=True))
    op.add_column("tickets", sa.Column("matricule", sa.String(40), nullable=True))
    op.add_column("tickets", sa.Column("numero_bs", sa.String(60), nullable=True))
    op.add_column(
        "tickets",
        sa.Column(
            "intake",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column("tickets", sa.Column("channel", sa.String(20), nullable=True))
    op.add_column("tickets", sa.Column("language", sa.String(10), nullable=True))

    op.alter_column(
        "tickets", "assure_cin", existing_type=sa.String(30), nullable=True
    )
    op.alter_column(
        "tickets", "assure_nom_complet", existing_type=sa.String(200), nullable=True
    )
    op.alter_column("tickets", "subject", existing_type=sa.String(500), nullable=True)
    op.alter_column("tickets", "description", existing_type=sa.Text(), nullable=True)

    op.create_index("ux_tickets_number", "tickets", ["number"], unique=True)
    op.create_index(
        "ux_tickets_conversation_id",
        "tickets",
        ["conversation_id"],
        unique=True,
        postgresql_where=sa.text("conversation_id IS NOT NULL"),
    )
    op.create_index("ix_tickets_matricule", "tickets", ["matricule"])


def downgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM tickets
                WHERE assure_cin IS NULL
                   OR assure_nom_complet IS NULL
                   OR subject IS NULL
                   OR description IS NULL
            ) THEN
                RAISE EXCEPTION
                    'Cannot downgrade ticket intake while incomplete drafts exist';
            END IF;
        END
        $$;
        """
    )

    op.drop_index("ix_tickets_matricule", table_name="tickets")
    op.drop_index("ux_tickets_conversation_id", table_name="tickets")
    op.drop_index("ux_tickets_number", table_name="tickets")

    op.alter_column("tickets", "description", existing_type=sa.Text(), nullable=False)
    op.alter_column(
        "tickets", "subject", existing_type=sa.String(500), nullable=False
    )
    op.alter_column(
        "tickets", "assure_nom_complet", existing_type=sa.String(200), nullable=False
    )
    op.alter_column("tickets", "assure_cin", existing_type=sa.String(30), nullable=False)

    op.drop_column("tickets", "language")
    op.drop_column("tickets", "channel")
    op.drop_column("tickets", "intake")
    op.drop_column("tickets", "numero_bs")
    op.drop_column("tickets", "matricule")
    op.drop_column("tickets", "societe")
    op.drop_column("tickets", "number")
