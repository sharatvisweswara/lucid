"""Register Plaid sources, persist Link handoffs and retire active Teller acquisition."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "e7a0b3d6f9c2"
down_revision = "d6f9a2c5e8b1"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TYPE streamkind ADD VALUE IF NOT EXISTS 'plaid'")
    op.execute("UPDATE streams SET enabled = false WHERE kind::text = 'teller' AND enabled")
    # streams.secret_id is unique and is the only FK to encrypted_secrets.
    # Deleting exactly those rows clears their stream references via ON DELETE SET NULL.
    op.execute("""
        DELETE FROM encrypted_secrets AS secret USING streams AS stream
        WHERE stream.kind::text = 'teller' AND secret.id = stream.secret_id
    """)
    # Keep original document attribution, observations and history. Already queued
    # generic polls consult can_sync before opening any provider connection.
    op.create_table(
        "plaid_setups",
        sa.Column("id", sa.String(48), primary_key=True),
        sa.Column("capability_hash", sa.String(64), unique=True, nullable=False),
        sa.Column("profile", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column(
            "repair_stream_id", UUID(as_uuid=True), sa.ForeignKey("streams.id", ondelete="CASCADE")
        ),
        sa.Column("stream_id", UUID(as_uuid=True)),
        sa.Column("item_id", sa.Text()),
        sa.Column("token_ciphertext", sa.Text()),
        sa.Column("link_ciphertext", sa.Text()),
        sa.Column("accounts", JSONB(), nullable=False),
    )


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM streams WHERE kind::text = 'plaid') OR
               EXISTS (SELECT FROM plaid_setups WHERE status NOT IN ('completed','cancelled')) THEN
                RAISE EXCEPTION 'Remove Plaid sources and pending setups before downgrade';
            END IF;
        END $$
    """)
    op.drop_table("plaid_setups")
