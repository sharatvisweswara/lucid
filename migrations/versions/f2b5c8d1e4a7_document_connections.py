"""Versioned supervised document connections, separate from factual links."""

from alembic import op

revision = "f2b5c8d1e4a7"
down_revision = "e1a4b7c0d3f6"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE association_coverage (
        document_id UUID PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
        report JSONB NOT NULL
    )
    """)
    op.execute("""
    CREATE TABLE association_observations (
        id BIGSERIAL NOT NULL,
        object_id UUID NOT NULL,
        document_id UUID NOT NULL,
        builder_id VARCHAR(80) NOT NULL,
        builder_revision VARCHAR(64) NOT NULL,
        class_id VARCHAR(80) NOT NULL,
        class_contract VARCHAR(64) NOT NULL,
        evidence_generation VARCHAR(64) NOT NULL,
        logical_key VARCHAR(64) NOT NULL,
        scope_key VARCHAR(64) NOT NULL,
        input_hash VARCHAR(64) NOT NULL,
        payload JSONB NOT NULL,
        candidate_after BIGINT NOT NULL,
        dirty BOOLEAN NOT NULL,
        coverage JSONB NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(object_id)
            REFERENCES understanding_object_revisions (id) ON DELETE CASCADE,
        FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE,
        UNIQUE (logical_key)
    )
    """)
    op.execute("""
    CREATE INDEX ix_association_candidates
    ON association_observations (builder_id, scope_key, id)
    """)
    op.execute("""
    CREATE INDEX ix_association_dirty ON association_observations (dirty, id)
    """)
    op.execute("""
    CREATE INDEX ix_association_observations_document_id
    ON association_observations (document_id)
    """)
    op.execute("""
    CREATE INDEX ix_association_observations_object_id
    ON association_observations (object_id)
    """)
    op.execute("""
    CREATE TABLE association_proposals (
        id UUID NOT NULL,
        builder_id VARCHAR(80) NOT NULL,
        builder_revision VARCHAR(64) NOT NULL,
        predicate VARCHAR(80) NOT NULL,
        semantic_key VARCHAR(64) NOT NULL,
        input_hash VARCHAR(64) NOT NULL,
        version INTEGER NOT NULL,
        left_document_id UUID NOT NULL,
        right_document_id UUID NOT NULL,
        comparison JSONB NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        UNIQUE (semantic_key, input_hash),
        UNIQUE (semantic_key, version),
        FOREIGN KEY(left_document_id) REFERENCES documents (id) ON DELETE CASCADE,
        FOREIGN KEY(right_document_id) REFERENCES documents (id) ON DELETE CASCADE
    )
    """)
    op.execute("""
    CREATE INDEX ix_association_proposals_left_document_id
    ON association_proposals (left_document_id)
    """)
    op.execute("""
    CREATE INDEX ix_association_proposals_right_document_id
    ON association_proposals (right_document_id)
    """)
    op.execute("""
    CREATE INDEX ix_association_proposals_semantic_key
    ON association_proposals (semantic_key)
    """)
    op.execute("""
    CREATE TABLE association_participants (
        proposal_id UUID NOT NULL,
        role VARCHAR(16) NOT NULL,
        object_id UUID NOT NULL,
        document_id UUID NOT NULL,
        logical_key VARCHAR(64) NOT NULL,
        input_hash VARCHAR(64) NOT NULL,
        payload JSONB NOT NULL,
        PRIMARY KEY (proposal_id, role),
        CHECK (role IN ('left', 'right')),
        FOREIGN KEY(proposal_id) REFERENCES association_proposals (id) ON DELETE CASCADE,
        FOREIGN KEY(object_id)
            REFERENCES understanding_object_revisions (id) ON DELETE CASCADE,
        FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE
    )
    """)
    op.execute("""
    CREATE INDEX ix_association_participants_document_id
    ON association_participants (document_id)
    """)
    op.execute("""
    CREATE INDEX ix_association_participants_logical_key
    ON association_participants (logical_key)
    """)
    op.execute("""
    CREATE INDEX ix_association_participants_object_id
    ON association_participants (object_id)
    """)
    op.execute("""
    CREATE TABLE association_decisions (
        id UUID NOT NULL,
        proposal_id UUID NOT NULL,
        version INTEGER NOT NULL,
        action VARCHAR(20) NOT NULL,
        idempotency_key UUID NOT NULL,
        payload_hash VARCHAR(64) NOT NULL,
        defer_until TIMESTAMP WITH TIME ZONE,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        UNIQUE (proposal_id, version),
        CHECK (action IN ('confirm', 'reject', 'defer', 'revoke', 'restore')),
        FOREIGN KEY(proposal_id) REFERENCES association_proposals (id) ON DELETE CASCADE,
        UNIQUE (idempotency_key)
    )
    """)
    op.execute("""
    CREATE INDEX ix_association_decisions_proposal_id ON association_decisions (proposal_id)
    """)
    op.execute("""
    CREATE TABLE association_review (
        proposal_id UUID NOT NULL,
        decision_id UUID NOT NULL,
        version INTEGER NOT NULL,
        status VARCHAR(20) NOT NULL,
        defer_until TIMESTAMP WITH TIME ZONE,
        PRIMARY KEY (proposal_id),
        FOREIGN KEY(proposal_id) REFERENCES association_proposals (id) ON DELETE CASCADE,
        FOREIGN KEY(decision_id) REFERENCES association_decisions (id) ON DELETE CASCADE
    )
    """)
    op.execute("""
    CREATE TABLE confirmed_associations (
        semantic_key VARCHAR(64) NOT NULL,
        proposal_id UUID NOT NULL,
        decision_id UUID NOT NULL,
        left_document_id UUID NOT NULL,
        right_document_id UUID NOT NULL,
        PRIMARY KEY (semantic_key),
        UNIQUE (proposal_id),
        FOREIGN KEY(proposal_id) REFERENCES association_proposals (id) ON DELETE CASCADE,
        UNIQUE (decision_id),
        FOREIGN KEY(decision_id) REFERENCES association_decisions (id) ON DELETE CASCADE,
        FOREIGN KEY(left_document_id) REFERENCES documents (id) ON DELETE CASCADE,
        FOREIGN KEY(right_document_id) REFERENCES documents (id) ON DELETE CASCADE
    )
    """)
    op.execute("""
    CREATE INDEX ix_confirmed_associations_left_document_id
    ON confirmed_associations (left_document_id)
    """)
    op.execute("""
    CREATE INDEX ix_confirmed_associations_right_document_id
    ON confirmed_associations (right_document_id)
    """)


def downgrade():
    op.drop_table("association_coverage")
    op.drop_table("confirmed_associations")
    op.drop_table("association_review")
    op.drop_table("association_decisions")
    op.drop_table("association_participants")
    op.drop_table("association_proposals")
    op.drop_table("association_observations")
