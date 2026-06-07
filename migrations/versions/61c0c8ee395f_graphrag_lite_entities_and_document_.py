"""graphrag-lite entities and document-entities

Revision ID: 61c0c8ee395f
Revises: b2f3a1c8d4e7
Create Date: 2026-06-06 14:53:36.241923

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "61c0c8ee395f"
down_revision: Union[str, None] = "b2f3a1c8d4e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "entities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", "entity_type", name="uq_entities_name_type"),
    )
    op.create_index("ix_entities_name", "entities", ["name"], unique=False)

    op.create_table(
        "document_entities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("mention_count", sa.Integer(), nullable=False),
        sa.Column("context", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["entity_id"], ["entities.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id", "entity_id", name="uq_document_entities"),
    )
    op.create_index(
        "ix_document_entities_document", "document_entities", ["document_id"], unique=False
    )
    op.create_index(
        "ix_document_entities_entity", "document_entities", ["entity_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_document_entities_entity", table_name="document_entities")
    op.drop_index("ix_document_entities_document", table_name="document_entities")
    op.drop_table("document_entities")
    op.drop_index("ix_entities_name", table_name="entities")
    op.drop_table("entities")
