"""add Slack summary stream kind and source

Revision ID: e8f0a1b2c3d4
Revises: d5e6f7a8b9c0
Create Date: 2026-08-20 00:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e8f0a1b2c3d4"
down_revision: str | Sequence[str] | None = "d5e6f7a8b9c0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("alter type streamkind add value if not exists 'slack'")
    op.execute("insert into sources (name) values ('slack') on conflict (name) do nothing")


def downgrade() -> None:
    # PostgreSQL enum values cannot be removed safely in place. Keep the value
    # and only remove the seed if it is unused, matching the project's existing
    # enum-downgrade policy.
    op.execute(
        "delete from sources where name = 'slack' "
        "and not exists (select 1 from documents d join sources s on s.id = d.source_id "
        "where s.name = 'slack')"
    )
