"""Separate general choices from specialist role defaults without rerouting saved selections."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "c3d8f2a0e741"
down_revision = "b2a6e94d7c31"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "model_routing_settings",
        sa.Column("role_defaults", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )


def downgrade():
    op.drop_column("model_routing_settings", "role_defaults")
