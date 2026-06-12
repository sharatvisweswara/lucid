"""add intelligence_sessions table

Revision ID: c7f2d9e1a4b8
Revises: a26875d4b1c2
Create Date: 2026-06-11 00:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "c7f2d9e1a4b8"
down_revision: Union[str, None] = "a26875d4b1c2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "intelligence_sessions",
        sa.Column(
            "id",
            UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("query", sa.Text, nullable=False),
        sa.Column("preview", sa.Text, nullable=False, server_default=""),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("mode in ('ask', 'search', 'chat')", name="ck_intelligence_sessions_mode"),
        sa.UniqueConstraint("mode", "query", name="uq_intelligence_sessions_mode_query"),
    )
    op.create_index(
        "ix_intelligence_sessions_updated_at",
        "intelligence_sessions",
        [sa.text("updated_at DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_intelligence_sessions_updated_at", table_name="intelligence_sessions")
    op.drop_table("intelligence_sessions")
