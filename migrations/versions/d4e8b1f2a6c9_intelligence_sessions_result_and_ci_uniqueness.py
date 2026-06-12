"""intelligence_sessions: add result column + case-insensitive uniqueness

Stores the full assistant exchange for chat sessions so the history rail can
restore a thread without re-running the model, and dedupes sessions on
``lower(query)`` while preserving the original casing for display.

Revision ID: d4e8b1f2a6c9
Revises: c7f2d9e1a4b8
Create Date: 2026-06-11 00:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "d4e8b1f2a6c9"
down_revision: Union[str, None] = "c7f2d9e1a4b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "intelligence_sessions",
        sa.Column("result", JSONB, nullable=True),
    )
    op.drop_constraint(
        "uq_intelligence_sessions_mode_query",
        "intelligence_sessions",
        type_="unique",
    )
    op.create_index(
        "uq_intelligence_sessions_mode_query_ci",
        "intelligence_sessions",
        ["mode", sa.text("lower(query)")],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "uq_intelligence_sessions_mode_query_ci",
        table_name="intelligence_sessions",
    )
    op.create_unique_constraint(
        "uq_intelligence_sessions_mode_query",
        "intelligence_sessions",
        ["mode", "query"],
    )
    op.drop_column("intelligence_sessions", "result")
