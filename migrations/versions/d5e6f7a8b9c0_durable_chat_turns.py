"""durable chat turns

Revision ID: d5e6f7a8b9c0
Revises: c4d5e6f7a8b9
Create Date: 2026-08-18 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d5e6f7a8b9c0"
down_revision: str | Sequence[str] | None = "c4d5e6f7a8b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_chat_conversations_status",
        "chat_conversations",
        type_="check",
    )
    op.create_check_constraint(
        "ck_chat_conversations_status",
        "chat_conversations",
        "status in ('processing', 'ready', 'failed', 'cancelled')",
    )
    op.drop_constraint("ck_chat_messages_status", "chat_messages", type_="check")
    op.create_check_constraint(
        "ck_chat_messages_status",
        "chat_messages",
        "status in ('pending', 'processing', 'ready', 'failed', 'cancelled')",
    )

    op.create_table(
        "chat_turns",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_message_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assistant_message_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="queued", nullable=False),
        sa.Column("attempt", sa.Integer(), server_default="0", nullable=False),
        sa.Column("event_sequence", sa.Integer(), server_default="0", nullable=False),
        sa.Column("procrastinate_job_id", sa.BigInteger(), nullable=True),
        sa.Column("phase", sa.String(length=64), server_default="queued", nullable=False),
        sa.Column("assistant_draft", sa.Text(), server_default="", nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status in ('queued', 'running', 'cancel_requested', "
            "'succeeded', 'failed', 'cancelled')",
            name="ck_chat_turns_status",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["chat_conversations.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_message_id"],
            ["chat_messages.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["assistant_message_id"],
            ["chat_messages.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("assistant_message_id"),
        sa.UniqueConstraint("idempotency_key"),
        sa.UniqueConstraint("user_message_id"),
    )
    op.create_index(
        "uq_chat_turns_one_active_per_conversation",
        "chat_turns",
        ["conversation_id"],
        unique=True,
        postgresql_where=sa.text("status in ('queued', 'running', 'cancel_requested')"),
    )
    op.create_index(
        "ix_chat_turns_status_updated_at",
        "chat_turns",
        ["status", "updated_at"],
    )

    op.create_table(
        "chat_turn_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("turn_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event", sa.String(length=64), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["turn_id"], ["chat_turns.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "turn_id",
            "sequence",
            name="uq_chat_turn_events_turn_sequence",
        ),
    )
    op.create_index(
        "ix_chat_turn_events_turn_sequence",
        "chat_turn_events",
        ["turn_id", "sequence"],
    )


def downgrade() -> None:
    op.drop_index("ix_chat_turn_events_turn_sequence", table_name="chat_turn_events")
    op.drop_table("chat_turn_events")
    op.drop_index("ix_chat_turns_status_updated_at", table_name="chat_turns")
    op.drop_index(
        "uq_chat_turns_one_active_per_conversation",
        table_name="chat_turns",
    )
    op.drop_table("chat_turns")

    op.drop_constraint("ck_chat_messages_status", "chat_messages", type_="check")
    op.create_check_constraint(
        "ck_chat_messages_status",
        "chat_messages",
        "status in ('ready', 'failed')",
    )
    op.drop_constraint(
        "ck_chat_conversations_status",
        "chat_conversations",
        type_="check",
    )
    op.create_check_constraint(
        "ck_chat_conversations_status",
        "chat_conversations",
        "status in ('processing', 'ready', 'failed')",
    )
