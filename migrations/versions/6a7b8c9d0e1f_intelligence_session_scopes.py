"""persist scoped Ask and Search session filters

Revision ID: 6a7b8c9d0e1f
Revises: 8c1d4e5f6a7b
Create Date: 2026-08-03 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "6a7b8c9d0e1f"
down_revision: str | Sequence[str] | None = "8c1d4e5f6a7b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "intelligence_sessions",
        sa.Column(
            "scope",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.drop_index("uq_intelligence_sessions_mode_query_ci", table_name="intelligence_sessions")
    op.create_index(
        "uq_intelligence_sessions_mode_query_scope_ci",
        "intelligence_sessions",
        ["mode", sa.text("lower(query)"), "scope"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_intelligence_sessions_mode_query_scope_ci", table_name="intelligence_sessions")
    op.create_index(
        "uq_intelligence_sessions_mode_query_ci",
        "intelligence_sessions",
        ["mode", sa.text("lower(query)")],
        unique=True,
    )
    op.drop_column("intelligence_sessions", "scope")
