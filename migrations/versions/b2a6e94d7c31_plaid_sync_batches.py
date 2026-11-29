"""Stage validated Plaid deltas until their local documents are durable."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "b2a6e94d7c31"
down_revision = "a7c9e1b4d6f2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("streams", sa.Column("plaid_next_poll_at", sa.DateTime(timezone=True)))
    op.create_table(
        "plaid_sync_batches",
        sa.Column(
            "stream_id",
            sa.Uuid(),
            sa.ForeignKey("streams.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("account_id", sa.Text(), primary_key=True),
        sa.Column("start_cursor", sa.Text(), nullable=True),
        sa.Column("next_cursor", sa.Text(), nullable=False),
        sa.Column("update_status", sa.Text(), nullable=False),
        sa.Column("account", JSONB(), nullable=False),
        sa.Column("changes", JSONB(), nullable=False),
        sa.Column("applied", sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_table("plaid_sync_batches")
    op.drop_column("streams", "plaid_next_poll_at")
