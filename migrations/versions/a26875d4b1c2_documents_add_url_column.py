"""documents: add url column

Revision ID: a26875d4b1c2
Revises: a1b2c3d4e5f6
Create Date: 2026-06-11 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a26875d4b1c2"
down_revision: Union[str, None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("url", sa.Text(), nullable=True))

    # Backfill from source_meta JSONB: try 'url', 'original_link', 'link' in order.
    # Only accept values that start with http:// or https://.
    op.execute(
        """
        update documents
        set url = coalesce(
            case when source_meta->>'url' like 'http://%'
                   or source_meta->>'url' like 'https://%'
                 then source_meta->>'url' end,
            case when source_meta->>'original_link' like 'http://%'
                   or source_meta->>'original_link' like 'https://%'
                 then source_meta->>'original_link' end,
            case when source_meta->>'link' like 'http://%'
                   or source_meta->>'link' like 'https://%'
                 then source_meta->>'link' end
        )
        where url is null
          and source_meta is not null
        """
    )

    op.create_index(
        "ix_documents_url",
        "documents",
        ["url"],
        postgresql_where=sa.text("url is not null"),
    )


def downgrade() -> None:
    op.drop_index("ix_documents_url", table_name="documents")
    op.drop_column("documents", "url")
