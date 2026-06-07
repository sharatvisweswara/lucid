"""docling: canonical_json on documents, structural metadata on chunks

Revision ID: d9e2b4f1c6a3
Revises: 61c0c8ee395f
Create Date: 2026-06-06 16:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "d9e2b4f1c6a3"
down_revision: Union[str, None] = "61c0c8ee395f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("canonical_json", JSONB(), nullable=True))
    op.add_column("chunks", sa.Column("section_path", sa.Text(), nullable=True))
    op.add_column("chunks", sa.Column("chunk_type", sa.String(length=50), nullable=True))
    op.add_column("chunks", sa.Column("page", sa.Integer(), nullable=True))
    op.add_column("chunks", sa.Column("meta", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("chunks", "meta")
    op.drop_column("chunks", "page")
    op.drop_column("chunks", "chunk_type")
    op.drop_column("chunks", "section_path")
    op.drop_column("documents", "canonical_json")
