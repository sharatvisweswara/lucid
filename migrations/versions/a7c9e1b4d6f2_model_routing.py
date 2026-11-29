"""Store model preferences and pin chat model identity without storing credentials."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "a7c9e1b4d6f2"
down_revision = "f8b1c4d7e0a3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "model_routing_settings",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("global_profile_id", sa.Text()),
        sa.Column(
            "preserve_native_defaults", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("overrides", pg.JSONB(), nullable=False),
    )
    # A running library previously used dedicated native roles even when their
    # environment variables were omitted. Retain this behavior on upgrade.
    op.execute(
        "INSERT INTO model_routing_settings(id,revision,overrides,preserve_native_defaults) "
        "SELECT 1,0,'{}'::jsonb,true WHERE EXISTS(SELECT 1 FROM documents)"
    )
    op.add_column("chat_conversations", sa.Column("model_profile", pg.JSONB()))
    op.execute(
        "UPDATE chat_conversations c SET model_profile=r.snapshot->'profile' "
        "FROM scheduled_ai_runs r WHERE r.conversation_id=c.id AND r.snapshot ? 'profile'"
    )


def downgrade():
    op.drop_column("chat_conversations", "model_profile")
    op.drop_table("model_routing_settings")
