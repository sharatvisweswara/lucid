"""Scope unconfirmed entity identities to their source documents.

Revision ID: d0f3a6b9c2e5
Revises: c9e2f5a8b3d6
"""

import sqlalchemy as sa
from alembic import op

revision = "d0f3a6b9c2e5"
down_revision = "c9e2f5a8b3d6"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "entities", sa.Column("identity_scope", sa.Text(), nullable=False, server_default="global")
    )
    op.drop_index("uq_entities_active_key", table_name="entities")
    op.create_index(
        "uq_entities_active_key",
        "entities",
        ["identity_scope", "name_key", "entity_type"],
        unique=True,
        postgresql_where=sa.text("canonical_entity_id IS NULL"),
    )


def downgrade():
    # Reverting cannot silently merge ambiguous identities into the old name-only key.
    connection = op.get_bind()
    if connection.scalar(
        sa.text("SELECT count(*) FROM entities WHERE identity_scope != 'global'")
    ):
        raise RuntimeError("Remove document-local generated entities before downgrading")
    op.drop_index("uq_entities_active_key", table_name="entities")
    op.drop_column("entities", "identity_scope")
    op.create_index(
        "uq_entities_active_key",
        "entities",
        ["name_key", "entity_type"],
        unique=True,
        postgresql_where=sa.text("canonical_entity_id IS NULL"),
    )
