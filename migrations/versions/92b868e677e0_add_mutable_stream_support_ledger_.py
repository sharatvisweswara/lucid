"""add mutable stream support: ledger columns and github/jira kinds

Revision ID: 92b868e677e0
Revises: e7c03216ce04
Create Date: 2026-06-07 23:22:22.485494

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '92b868e677e0'
down_revision: Union[str, None] = 'e7c03216ce04'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Extend StreamKind enum with github and jira
    op.execute("alter type streamkind add value 'github'")
    op.execute("alter type streamkind add value 'jira'")

    # Add mutable-item columns to stream_triage_ledger
    op.add_column('stream_triage_ledger', sa.Column('source_version', sa.Text(), nullable=True))
    op.add_column('stream_triage_ledger', sa.Column('content_hash', sa.Text(), nullable=True))
    op.add_column('stream_triage_ledger', sa.Column('last_ingested_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_triage_ledger_content_hash', 'stream_triage_ledger', ['content_hash'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_triage_ledger_content_hash', table_name='stream_triage_ledger')
    op.drop_column('stream_triage_ledger', 'last_ingested_at')
    op.drop_column('stream_triage_ledger', 'content_hash')
    op.drop_column('stream_triage_ledger', 'source_version')

    # Enum values cannot be removed in PostgreSQL; recreate the enum if downgrade is needed
    op.execute("alter type streamkind rename to streamkind_old")
    op.execute("create type streamkind as enum ('rss', 'email', 'calendar')")
    op.execute(
        "alter table streams alter column kind type streamkind using kind::text::streamkind"
    )
    op.execute("drop type streamkind_old")
