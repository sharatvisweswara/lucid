"""seed source types

Revision ID: 9d2e7f0a1b3c
Revises: 8c1d4e5f6a7b
Create Date: 2026-06-17 00:00:00.000000

"""

from alembic import op

# revision identifiers, used by Alembic.
revision = "9d2e7f0a1b3c"
down_revision = "8c1d4e5f6a7b"
branch_labels = None
depends_on = None

SOURCE_TYPES = ("url", "file", "note", "rss", "email")


def upgrade() -> None:
    values = ", ".join(f"('{name}')" for name in SOURCE_TYPES)
    op.execute(f"insert into sources (name) values {values} on conflict (name) do nothing")


def downgrade() -> None:
    names = ", ".join(f"'{name}'" for name in SOURCE_TYPES)
    op.execute(f"delete from sources where name in ({names})")
