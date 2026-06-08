"""stream_mode_and_archived_at

Revision ID: e7c03216ce04
Revises: 3be210c06414
Create Date: 2026-06-07 23:11:49.799462

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'e7c03216ce04'
down_revision: Union[str, None] = '3be210c06414'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_stream_mode = postgresql.ENUM('inbox', 'capture', name='streammode', create_type=False)


def upgrade() -> None:
    op.execute("create type streammode as enum ('inbox', 'capture')")

    # Add mode as nullable first so existing rows don't violate NOT NULL.
    op.add_column(
        'streams',
        sa.Column('mode', _stream_mode, nullable=True),
    )
    # Backfill: rss → inbox, everything else → capture.
    op.execute("update streams set mode = 'inbox' where kind = 'rss'")
    op.execute("update streams set mode = 'capture' where kind != 'rss'")
    op.alter_column('streams', 'mode', nullable=False)

    op.add_column(
        'documents',
        sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        'ix_documents_stream_archived',
        'documents',
        ['stream_id', 'archived_at'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index('ix_documents_stream_archived', table_name='documents')
    op.drop_column('documents', 'archived_at')
    op.drop_column('streams', 'mode')
    _stream_mode.drop(op.get_bind(), checkfirst=True)
