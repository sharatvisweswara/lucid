"""stream_triage_tables

Revision ID: 3be210c06414
Revises: 38f526b74f99
Create Date: 2026-06-07 16:52:28.746246

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '3be210c06414'
down_revision: Union[str, None] = '38f526b74f99'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_triage_disposition = postgresql.ENUM(
    'indexed', 'quarantined', 'rejected',
    name='triagedisposition',
    create_type=False,
)


def upgrade() -> None:
    op.execute("create type triagedisposition as enum ('indexed', 'quarantined', 'rejected')")

    op.create_table(
        'email_triage_config',
        sa.Column('stream_id', sa.UUID(), nullable=False),
        sa.Column('allow_senders', postgresql.ARRAY(sa.Text()), nullable=False, server_default='{}'),
        sa.Column('deny_senders', postgresql.ARRAY(sa.Text()), nullable=False, server_default='{}'),
        sa.Column('allow_domains', postgresql.ARRAY(sa.Text()), nullable=False, server_default='{}'),
        sa.Column('deny_domains', postgresql.ARRAY(sa.Text()), nullable=False, server_default='{}'),
        sa.Column('drop_bulk', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('run_classifier', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('promotional_threshold', sa.Float(), nullable=False, server_default='0.6'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['stream_id'], ['streams.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('stream_id'),
    )

    op.create_table(
        'stream_triage_ledger',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('stream_id', sa.UUID(), nullable=False),
        sa.Column('external_id', sa.Text(), nullable=False),
        sa.Column('disposition', _triage_disposition, nullable=False),
        sa.Column('scores', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('labels', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('decided_by_rule', sa.Text(), nullable=False),
        sa.Column('classifier_version', sa.Text(), nullable=True),
        sa.Column('policy_version', sa.Text(), nullable=False),
        sa.Column('document_id', sa.UUID(), nullable=True),
        sa.Column('message_ref', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('review_decision', sa.Text(), nullable=True),
        sa.Column('review_reason_code', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['stream_id'], ['streams.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('stream_id', 'external_id', name='uq_triage_ledger_stream_external'),
    )
    op.create_index(
        'ix_triage_ledger_stream_disposition',
        'stream_triage_ledger',
        ['stream_id', 'disposition'],
    )


def downgrade() -> None:
    op.drop_index('ix_triage_ledger_stream_disposition', table_name='stream_triage_ledger')
    op.drop_table('stream_triage_ledger')
    op.drop_table('email_triage_config')
    _triage_disposition.drop(op.get_bind(), checkfirst=True)
