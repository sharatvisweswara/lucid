"""Immutable interpretations and append-only user corrections."""

import sqlalchemy as sa
from alembic import op

revision = "e1a4b7c0d3f6"
down_revision = "d0f3a6b9c2e5"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "summaries",
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.execute("""
    CREATE TABLE understanding_revisions (
        id UUID NOT NULL,
        document_id UUID NOT NULL,
        evidence_generation VARCHAR(64) NOT NULL,
        payload_hash VARCHAR(64) NOT NULL,
        report JSONB NOT NULL,
        contracts JSONB NOT NULL,
        lineage JSONB NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        UNIQUE (document_id, payload_hash),
        FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE
    )
    """)
    op.execute("""
    CREATE INDEX ix_understanding_revisions_document_id
    ON understanding_revisions (document_id)
    """)
    op.execute("""
    CREATE TABLE understanding_object_revisions (
        id UUID NOT NULL,
        revision_id UUID NOT NULL,
        class_id VARCHAR(80) NOT NULL,
        source_key VARCHAR(64),
        origin VARCHAR(20) NOT NULL,
        payload JSONB NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(revision_id) REFERENCES understanding_revisions (id) ON DELETE CASCADE
    )
    """)
    op.execute("""
    CREATE INDEX ix_understanding_object_revisions_revision_id
    ON understanding_object_revisions (revision_id)
    """)
    op.execute("""
    CREATE TABLE understanding_state (
        document_id UUID NOT NULL,
        revision_id UUID NOT NULL,
        correction_version INTEGER NOT NULL,
        summary_stale BOOLEAN NOT NULL,
        PRIMARY KEY (document_id),
        FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE,
        FOREIGN KEY(revision_id) REFERENCES understanding_revisions (id) ON DELETE CASCADE
    )
    """)
    op.execute("""
    CREATE TABLE understanding_corrections (
        id UUID NOT NULL,
        document_id UUID NOT NULL,
        revision_id UUID NOT NULL,
        version INTEGER NOT NULL,
        idempotency_key UUID NOT NULL,
        payload_hash VARCHAR(64) NOT NULL,
        undo_id UUID,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        UNIQUE (document_id, version),
        UNIQUE (document_id, idempotency_key),
        FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE,
        FOREIGN KEY(revision_id) REFERENCES understanding_revisions (id) ON DELETE CASCADE,
        FOREIGN KEY(undo_id) REFERENCES understanding_corrections (id) ON DELETE CASCADE
    )
    """)
    op.execute("""
    CREATE INDEX ix_understanding_corrections_document_id
    ON understanding_corrections (document_id)
    """)
    op.execute("""
    CREATE TABLE understanding_correction_operations (
        id UUID NOT NULL,
        decision_id UUID NOT NULL,
        target_id UUID,
        before_values JSONB,
        position INTEGER NOT NULL,
        class_id VARCHAR(80) NOT NULL,
        kind VARCHAR(32) NOT NULL,
        payload JSONB NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(decision_id) REFERENCES understanding_corrections (id)
    ON DELETE CASCADE,
        FOREIGN KEY(target_id) REFERENCES understanding_object_revisions (id)
    ON DELETE CASCADE
    )
    """)
    op.execute("""
    CREATE INDEX ix_understanding_correction_operations_decision_id
    ON understanding_correction_operations (decision_id)
    """)
    op.execute("""
    CREATE TABLE effective_categories (
        document_id UUID NOT NULL,
        class_id VARCHAR(80) NOT NULL,
        evidence_generation VARCHAR(64) NOT NULL,
        contract VARCHAR(64) NOT NULL,
        classification_generation VARCHAR(64) NOT NULL,
        selected BOOLEAN NOT NULL,
        origin VARCHAR(20) NOT NULL,
        PRIMARY KEY (document_id, class_id),
        FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE
    )
    """)
    op.execute("""
    CREATE INDEX ix_effective_categories_selected
    ON effective_categories (class_id, selected)
    """)


def downgrade():
    op.drop_column("summaries", "is_current")
    op.drop_table("effective_categories")
    op.drop_table("understanding_correction_operations")
    op.drop_table("understanding_corrections")
    op.drop_table("understanding_state")
    op.drop_table("understanding_object_revisions")
    op.drop_table("understanding_revisions")
