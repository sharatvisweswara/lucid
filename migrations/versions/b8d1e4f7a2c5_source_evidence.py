"""Source evidence snapshots for generic document understanding.

Revision ID: b8d1e4f7a2c5
Revises: a6c8d0e2f4b6
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b8d1e4f7a2c5"
down_revision = "a6c8d0e2f4b6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("evidence_generation", sa.String(64), nullable=True))
    op.create_table(
        "evidence_versions",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column(
            "document_id",
            sa.UUID(),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("generation", sa.String(64), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("document_id", "generation"),
    )
    op.create_index("ix_evidence_versions_document_id", "evidence_versions", ["document_id"])


def downgrade() -> None:
    op.drop_table("evidence_versions")
    op.drop_column("documents", "evidence_generation")
