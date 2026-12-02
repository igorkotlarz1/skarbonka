"""Settlements (M9): `paid` status, paid_at, refund transfers, at most one draft.

Revision ID: c621e6836e39
Revises: 03ed1d637f7f
Create Date: 2026-12-02 12:13:07.257661

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c621e6836e39"
down_revision: str | Sequence[str] | None = "03ed1d637f7f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "settlement_payments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("settlement_id", sa.Integer(), nullable=False),
        sa.Column("transaction_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("matched_by", sa.String(length=8), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "matched_by IN ('auto', 'manual')", name=op.f("ck_settlement_payments_matched_by")
        ),
        sa.ForeignKeyConstraint(
            ["settlement_id"],
            ["settlements.id"],
            name=op.f("fk_settlement_payments_settlement_id_settlements"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id"],
            ["transactions.id"],
            name=op.f("fk_settlement_payments_transaction_id_transactions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_settlement_payments")),
        sa.UniqueConstraint("transaction_id", name=op.f("uq_settlement_payments_transaction_id")),
    )
    op.create_index(
        op.f("ix_settlement_payments_settlement_id"),
        "settlement_payments",
        ["settlement_id"],
        unique=False,
    )
    op.add_column("settlements", sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_constraint(op.f("ck_settlements_status"), "settlements", type_="check")
    op.create_check_constraint(
        op.f("ck_settlements_status"), "settlements", "status IN ('draft', 'sent', 'paid')"
    )
    op.create_index(
        "uq_settlements_one_draft",
        "settlements",
        ["status"],
        unique=True,
        postgresql_where="status = 'draft'",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        "uq_settlements_one_draft", table_name="settlements", postgresql_where="status = 'draft'"
    )
    op.execute("UPDATE settlements SET status = 'sent' WHERE status = 'paid'")
    op.drop_constraint(op.f("ck_settlements_status"), "settlements", type_="check")
    op.create_check_constraint(
        op.f("ck_settlements_status"), "settlements", "status IN ('draft', 'sent')"
    )
    op.drop_column("settlements", "paid_at")
    op.drop_index(op.f("ix_settlement_payments_settlement_id"), table_name="settlement_payments")
    op.drop_table("settlement_payments")
