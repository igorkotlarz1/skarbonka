"""Settlements (M11): the last Gmail draft id and when it was made.

Revision ID: 5b1e2d7a9c40
Revises: c621e6836e39
Create Date: 2026-12-19 10:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5b1e2d7a9c40"
down_revision: str | Sequence[str] | None = "c621e6836e39"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("settlements", sa.Column("gmail_draft_id", sa.String(length=64), nullable=True))
    op.add_column("settlements", sa.Column("drafted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("settlements", "drafted_at")
    op.drop_column("settlements", "gmail_draft_id")
