"""Durable document understanding runs.

Revision ID: c9e2f5a8b3d6
Revises: b8d1e4f7a2c5
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c9e2f5a8b3d6"
down_revision = "b8d1e4f7a2c5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "understanding_runs",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column(
            "document_id",
            sa.UUID(),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("evidence_generation", sa.String(64), nullable=False),
        sa.Column("policy_generation", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("report", postgresql.JSONB(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("request_generation", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("document_id", "evidence_generation", "policy_generation"),
    )
    op.create_index("ix_understanding_runs_document_id", "understanding_runs", ["document_id"])
    from hermione.activity.native import NATIVE_SQL

    op.execute(NATIVE_SQL)


def downgrade() -> None:
    op.drop_table("understanding_runs")
