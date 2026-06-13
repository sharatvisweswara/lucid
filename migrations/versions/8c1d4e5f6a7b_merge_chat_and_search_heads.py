"""merge chat and search heads

Revision ID: 8c1d4e5f6a7b
Revises: 5d7b8e9c1a2f, 7f6d0a1b2c3d
Create Date: 2026-06-12 00:00:01.000000

"""

from collections.abc import Sequence

revision: str = "8c1d4e5f6a7b"
down_revision: str | Sequence[str] | None = (
    "5d7b8e9c1a2f",
    "7f6d0a1b2c3d",
)
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
