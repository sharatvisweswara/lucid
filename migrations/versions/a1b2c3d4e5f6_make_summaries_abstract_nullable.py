"""make summaries.abstract nullable

Revision ID: a1b2c3d4e5f6
Revises: f3a9c1d2e8b5
Create Date: 2026-06-10 00:00:00.000000

Migration f3a9c1d2e8b5 renamed summaries.content to abstract but was
applied to some instances before the nullable=True parameter was added to
the alter_column call. This migration relaxes the constraint on those
instances. On instances where the column is already nullable it is a no-op.

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = "f3a9c1d2e8b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("summaries", "abstract", existing_type=sa.Text(), nullable=True)


def downgrade() -> None:
    op.alter_column("summaries", "abstract", existing_type=sa.Text(), nullable=False)
