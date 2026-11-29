"""Persist editable schedules, historical runs and fenced execution attempts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "f8b1c4d7e0a3"
down_revision = "e7a0b3d6f9c2"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ai_schedules",
        sa.Column("id", pg.UUID(), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("definition", pg.JSONB(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("next_due_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_ai_schedules_next_due_at", "ai_schedules", ["next_due_at"])
    op.create_table(
        "ai_schedule_revisions",
        sa.Column("schedule_id", pg.UUID(), sa.ForeignKey("ai_schedules.id"), primary_key=True),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("definition", pg.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_table(
        "scheduled_ai_runs",
        sa.Column("id", pg.UUID(), primary_key=True),
        sa.Column("schedule_id", pg.UUID(), sa.ForeignKey("ai_schedules.id")),
        sa.Column("revision", sa.Integer()),
        sa.Column("trigger", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("request_key", sa.String(128), unique=True),
        sa.Column("request_hash", sa.String(64)),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("snapshot", pg.JSONB(), nullable=False),
        sa.Column("manifest", pg.JSONB()),
        sa.Column("coverage", pg.JSONB(), nullable=False),
        sa.Column(
            "conversation_id", pg.UUID(), sa.ForeignKey("chat_conversations.id"), unique=True
        ),
        sa.Column("turn_id", pg.UUID(), sa.ForeignKey("chat_turns.id"), unique=True),
        sa.Column("assistant_message_id", pg.UUID(), sa.ForeignKey("chat_messages.id")),
        sa.Column("error_code", sa.String(64)),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "uq_scheduled_ai_occurrence",
        "scheduled_ai_runs",
        ["schedule_id", "scheduled_for"],
        unique=True,
        postgresql_where=sa.text("trigger = 'scheduled'"),
    )
    op.create_index(
        "uq_scheduled_ai_active",
        "scheduled_ai_runs",
        ["schedule_id"],
        unique=True,
        postgresql_where=sa.text("status in ('queued','running')"),
    )
    op.create_index("ix_scheduled_ai_history", "scheduled_ai_runs", ["created_at", "id"])
    op.create_index("ix_scheduled_ai_state", "scheduled_ai_runs", ["status", "created_at"])
    op.create_table(
        "scheduled_ai_attempts",
        sa.Column("run_id", pg.UUID(), sa.ForeignKey("scheduled_ai_runs.id"), primary_key=True),
        sa.Column("number", sa.Integer(), primary_key=True),
        sa.Column("claim", pg.UUID(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("job_id", sa.BigInteger()),
        sa.Column("retry_key", sa.String(128)),
        sa.Column("error_code", sa.String(64)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True)),
        sa.Column("dispatched_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("run_id", "retry_key"),
    )


def downgrade():
    for table in (
        "scheduled_ai_attempts",
        "scheduled_ai_runs",
        "ai_schedule_revisions",
        "ai_schedules",
    ):
        op.drop_table(table)
