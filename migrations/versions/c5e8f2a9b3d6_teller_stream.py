"""Read-only Teller source kind; observations reuse the generic journal."""

from alembic import op

revision = "c5e8f2a9b3d6"
down_revision = "b4d7e1f8a2c5"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TYPE streamkind ADD VALUE IF NOT EXISTS 'teller'")


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM streams WHERE kind::text = 'teller') THEN
                RAISE EXCEPTION 'Remove Teller sources before downgrading';
            END IF;
        END $$
    """)
    # Enum values cannot be removed in place; no source is relabelled or deleted.
