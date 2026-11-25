"""Record rule confirmations distinctly from personal review decisions."""

from alembic import op

revision = "a3c6d9e2f5b8"
down_revision = "f2b5c8d1e4a7"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "ALTER TABLE association_decisions ADD COLUMN origin VARCHAR(16) NOT NULL DEFAULT 'user'"
    )
    op.execute("ALTER TABLE association_decisions ADD COLUMN policy JSONB")
    op.execute("""
        ALTER TABLE association_decisions ADD CONSTRAINT ck_association_decision_origin CHECK (
            (origin = 'user' AND policy IS NULL) OR
            (origin = 'rule' AND action = 'confirm' AND policy IS NOT NULL
             AND jsonb_typeof(policy) = 'object')
        )
    """)


def downgrade():
    # Downgrading rule decisions would falsely relabel them as personal approvals.
    # Fail before DDL if rule lineage exists, rather than silently discarding it.
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM association_decisions WHERE origin = 'rule') THEN
                RAISE EXCEPTION 'Revert to a pre-policy backup to downgrade rule decisions';
            END IF;
        END $$
    """)
    op.execute("ALTER TABLE association_decisions DROP CONSTRAINT ck_association_decision_origin")
    op.execute("ALTER TABLE association_decisions DROP COLUMN policy")
    op.execute("ALTER TABLE association_decisions DROP COLUMN origin")
