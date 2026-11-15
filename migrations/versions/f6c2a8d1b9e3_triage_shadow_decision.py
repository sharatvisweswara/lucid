"""Add observation-only shadow decision report to the triage ledger.

Revision ID: f6c2a8d1b9e3
Revises: e8f2b3c4d5e6
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f6c2a8d1b9e3"
down_revision: str | Sequence[str] | None = "e8f2b3c4d5e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "stream_triage_ledger",
        sa.Column("shadow_decision", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("stream_triage_ledger", "shadow_decision")
