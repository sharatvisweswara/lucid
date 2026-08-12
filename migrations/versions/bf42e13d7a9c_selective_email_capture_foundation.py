"""add selective email capture ledger foundation

Revision ID: bf42e13d7a9c
Revises: 7b8c9d0e1f2a
Create Date: 2026-08-11 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "bf42e13d7a9c"
down_revision: str | Sequence[str] | None = "7b8c9d0e1f2a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("alter type triagedisposition add value if not exists 'skipped'")
    op.execute("alter type triagedisposition add value if not exists 'pending'")

    op.add_column(
        "stream_triage_ledger",
        sa.Column("signal_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "stream_triage_ledger",
        sa.Column("last_signal_checked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "stream_triage_ledger",
        sa.Column("signal_matched_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "stream_triage_ledger",
        sa.Column(
            "capture_attempts",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.add_column(
        "stream_triage_ledger",
        sa.Column("capture_last_error", sa.Text(), nullable=True),
    )
    op.add_column(
        "stream_triage_ledger",
        sa.Column("next_capture_retry_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_triage_ledger_stream_disposition_signal_checked",
        "stream_triage_ledger",
        ["stream_id", "disposition", "last_signal_checked_at"],
    )
    op.create_index(
        "ix_triage_ledger_stream_disposition_capture_retry",
        "stream_triage_ledger",
        ["stream_id", "disposition", "next_capture_retry_at"],
    )
    op.create_check_constraint(
        "ck_triage_ledger_selective_without_document",
        "stream_triage_ledger",
        "disposition::text not in ('skipped', 'pending') or document_id is null",
    )

    op.create_table(
        "email_message_locations",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ledger_id", sa.BigInteger(), nullable=False),
        sa.Column("stream_id", sa.UUID(), nullable=False),
        sa.Column("mailbox", sa.Text(), nullable=False),
        sa.Column("uidvalidity", sa.BigInteger(), nullable=False),
        sa.Column("uid", sa.BigInteger(), nullable=False),
        sa.Column(
            "flags",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.Column("present", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "last_checked_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["ledger_id"], ["stream_triage_ledger.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["stream_id"], ["streams.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "stream_id",
            "mailbox",
            "uidvalidity",
            "uid",
            name="uq_email_message_locations_stream_mailbox_uid",
        ),
    )
    op.create_index(
        "ix_email_message_locations_ledger_id",
        "email_message_locations",
        ["ledger_id"],
    )
    op.create_index(
        "ix_email_message_locations_stream_present_checked",
        "email_message_locations",
        ["stream_id", "present", "last_checked_at"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    has_selective_data = bind.scalar(
        sa.text(
            "select exists ("
            "select 1 from email_message_locations"
            ") or exists ("
            "select 1 from stream_triage_ledger "
            "where disposition in ('skipped', 'pending') "
            "or signal_snapshot is not null "
            "or last_signal_checked_at is not null "
            "or signal_matched_at is not null "
            "or capture_attempts <> 0 "
            "or capture_last_error is not null "
            "or next_capture_retry_at is not null"
            ")"
        )
    )
    if has_selective_data:
        raise RuntimeError(
            "Cannot downgrade selective email capture while selective-capture data exists. "
            "Preserve or explicitly remove that data before a deliberate rollback."
        )

    op.drop_index("ix_email_message_locations_stream_present_checked", "email_message_locations")
    op.drop_index("ix_email_message_locations_ledger_id", "email_message_locations")
    op.drop_table("email_message_locations")
    op.drop_constraint(
        "ck_triage_ledger_selective_without_document",
        "stream_triage_ledger",
        type_="check",
    )
    op.drop_index("ix_triage_ledger_stream_disposition_capture_retry", "stream_triage_ledger")
    op.drop_index("ix_triage_ledger_stream_disposition_signal_checked", "stream_triage_ledger")
    op.drop_column("stream_triage_ledger", "next_capture_retry_at")
    op.drop_column("stream_triage_ledger", "capture_last_error")
    op.drop_column("stream_triage_ledger", "capture_attempts")
    op.drop_column("stream_triage_ledger", "signal_matched_at")
    op.drop_column("stream_triage_ledger", "last_signal_checked_at")
    op.drop_column("stream_triage_ledger", "signal_snapshot")

    # PostgreSQL cannot remove enum values in place. Recreate the prior type
    # only after proving no new-state values remain.
    op.execute("alter type triagedisposition rename to triagedisposition_old")
    op.execute("create type triagedisposition as enum ('indexed', 'quarantined', 'rejected')")
    op.execute(
        "alter table stream_triage_ledger alter column disposition "
        "type triagedisposition using disposition::text::triagedisposition"
    )
    op.execute("drop type triagedisposition_old")
