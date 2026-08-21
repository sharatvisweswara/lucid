"""merge Slack and snooze migration heads

Revision ID: e8f2b3c4d5e6
Revises: e8f0a1b2c3d4, e8f1a2b3c4d5
Create Date: 2026-08-20 00:00:00.000000
"""

from collections.abc import Sequence

revision: str = "e8f2b3c4d5e6"
down_revision: str | Sequence[str] | None = ("e8f0a1b2c3d4", "e8f1a2b3c4d5")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
