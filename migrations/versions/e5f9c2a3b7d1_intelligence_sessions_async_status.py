"""intelligence_sessions: async job status + ask/search-only

Turns intelligence sessions into async jobs: a row is created ``pending``, a
worker fills ``result`` and flips ``status`` to ``ready`` (or ``failed`` with an
``error``). Chat leaves this table — it gets its own history layer later — so the
mode check narrows to ('ask', 'search').

Existing rows are cleared: legacy ask/search rows predate the result/status
model (no stored result) and chat rows are no longer allowed. Intelligence
history is regenerable, so dropping it is safe.

Revision ID: e5f9c2a3b7d1
Revises: d4e8b1f2a6c9
Create Date: 2026-06-11 00:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e5f9c2a3b7d1"
down_revision: Union[str, None] = "d4e8b1f2a6c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("delete from intelligence_sessions")
    op.add_column(
        "intelligence_sessions",
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
    )
    op.add_column(
        "intelligence_sessions",
        sa.Column("error", sa.Text, nullable=True),
    )
    op.create_check_constraint(
        "ck_intelligence_sessions_status",
        "intelligence_sessions",
        "status in ('pending', 'processing', 'ready', 'failed')",
    )
    op.drop_constraint(
        "ck_intelligence_sessions_mode",
        "intelligence_sessions",
        type_="check",
    )
    op.create_check_constraint(
        "ck_intelligence_sessions_mode",
        "intelligence_sessions",
        "mode in ('ask', 'search')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_intelligence_sessions_mode",
        "intelligence_sessions",
        type_="check",
    )
    op.create_check_constraint(
        "ck_intelligence_sessions_mode",
        "intelligence_sessions",
        "mode in ('ask', 'search', 'chat')",
    )
    op.drop_constraint(
        "ck_intelligence_sessions_status",
        "intelligence_sessions",
        type_="check",
    )
    op.drop_column("intelligence_sessions", "error")
    op.drop_column("intelligence_sessions", "status")
