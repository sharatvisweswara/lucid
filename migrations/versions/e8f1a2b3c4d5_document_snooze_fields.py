"""document snooze fields

Revision ID: e8f1a2b3c4d5
Revises: d5e6f7a8b9c0
Create Date: 2026-08-20 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e8f1a2b3c4d5"
down_revision: str | Sequence[str] | None = "d5e6f7a8b9c0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "documents", sa.Column("snoozed_until", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "documents", sa.Column("resurfaced_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index(
        "ix_documents_snoozed_due",
        "documents",
        ["snoozed_until"],
        postgresql_where=sa.text("snoozed_until IS NOT NULL AND archived_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_documents_snoozed_due", table_name="documents")
    op.drop_column("documents", "resurfaced_at")
    op.drop_column("documents", "snoozed_until")
