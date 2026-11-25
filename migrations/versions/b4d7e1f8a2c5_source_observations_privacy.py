"""Read-only Privacy streams and generic versioned source observations."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b4d7e1f8a2c5"
down_revision = "a3c6d9e2f5b8"
branch_labels = None
depends_on = None


def upgrade():
    # The new value is not used in this migration transaction.
    op.execute("ALTER TYPE streamkind ADD VALUE IF NOT EXISTS 'privacy'")
    op.create_table(
        "source_observations",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "stream_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("streams.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("record_type", sa.String(40), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "document_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("documents.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "observed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_source_observations_item",
        "source_observations",
        ["stream_id", "record_type", "external_id", "id"],
    )
    op.create_index("ix_source_observations_document", "source_observations", ["document_id"])


def downgrade():
    # PostgreSQL enum values cannot be removed in place. Downgrading requires
    # removing Privacy sources first; never relabel their kind as another source.
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM streams WHERE kind::text = 'privacy') THEN
                RAISE EXCEPTION 'Remove Privacy sources before downgrading';
            END IF;
        END $$
    """)
    op.drop_table("source_observations")
