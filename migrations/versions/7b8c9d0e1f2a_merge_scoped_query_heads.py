"""merge scoped-query and connector migration heads

Revision ID: 7b8c9d0e1f2a
Revises: 6a7b8c9d0e1f, b8e9f0a1c2d3
Create Date: 2026-08-03 00:00:01.000000
"""

from collections.abc import Sequence

revision: str = "7b8c9d0e1f2a"
down_revision: str | Sequence[str] | None = ("6a7b8c9d0e1f", "b8e9f0a1c2d3")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
