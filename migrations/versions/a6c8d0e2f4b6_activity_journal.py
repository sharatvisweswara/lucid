"""Start recording operational activity; no historical backfill.

Revision ID: a6c8d0e2f4b6
Revises: f6c2a8d1b9e3
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "a6c8d0e2f4b6"
down_revision = "f6c2a8d1b9e3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "activity_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.String(100), nullable=False),
        sa.Column("parent_run_id", sa.String(100)),
        sa.Column("job_id", sa.BigInteger()),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("stage", sa.String(32), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("message", sa.String(240), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.Column("duration_ms", sa.BigInteger()),
        sa.Column("stream_id", sa.String(36)),
        sa.Column("document_id", sa.String(36)),
        sa.Column("source_name", sa.String(160)),
        sa.Column("document_title", sa.String(160)),
        sa.Column("counts", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    for name, columns in (
        ("ix_activity_category_id", ["category", "id"]),
        ("ix_activity_status_id", ["status", "id"]),
        ("ix_activity_run_id", ["run_id", "id"]),
        ("ix_activity_job_id", ["job_id", "id"]),
        ("ix_activity_occurred_at", ["occurred_at"]),
    ):
        op.create_index(name, "activity_events", columns)
    op.create_table(
        "activity_runs",
        sa.Column("run_id", sa.String(100), primary_key=True),
        sa.Column(
            "latest_event_id",
            sa.BigInteger(),
            sa.ForeignKey("activity_events.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("job_id", sa.BigInteger()),
        sa.Column("terminal", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_owner", sa.String(36)),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "ix_activity_runs_open", "activity_runs", ["terminal", "updated_at", "latest_event_id"]
    )
    op.create_index("ix_activity_runs_job", "activity_runs", ["job_id", "terminal"])
    op.create_index(
        "ix_activity_runs_latest_event", "activity_runs", ["latest_event_id"], unique=True
    )
    op.create_index("ix_activity_parent_id", "activity_events", ["parent_run_id", "id"])
    # Existing installs already have the native queue; new installs get the
    # trigger immediately after queue schema installation in lucid-migrate.
    from lucid.activity.native import NATIVE_SQL

    op.execute(NATIVE_SQL)


def downgrade():
    # The identity migration can restore the original prefix on downgrade.
    # Remove either historical spelling before dropping the Activity tables.
    for prefix in ("lucid", "hermione"):
        op.execute(f"""DO $$ BEGIN
            IF to_regclass('procrastinate_jobs') IS NOT NULL THEN
                DROP TRIGGER IF EXISTS {prefix}_activity_queue ON procrastinate_jobs;
            END IF;
        END $$""")
        op.execute(f"DROP TRIGGER IF EXISTS {prefix}_activity_identifier ON activity_events")
        op.execute(f"DROP TRIGGER IF EXISTS {prefix}_activity_projection ON activity_events")
        for suffix in ("queue_event", "allocate_id", "project_run"):
            op.execute(f"DROP FUNCTION IF EXISTS {prefix}_activity_{suffix}()")
    op.drop_table("activity_runs")
    op.drop_table("activity_events")
