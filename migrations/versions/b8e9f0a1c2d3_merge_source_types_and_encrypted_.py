"""merge source types and encrypted secret heads

Revision ID: b8e9f0a1c2d3
Revises: 9d2e7f0a1b3c, f1c3d4e5b6a7
Create Date: 2026-06-21 00:00:00.000000

"""

from collections.abc import Sequence

revision: str = "b8e9f0a1c2d3"
down_revision: str | Sequence[str] | None = (
    "9d2e7f0a1b3c",
    "f1c3d4e5b6a7",
)
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
