"""Move persisted application identities to Lucid without replacing user data.

Revision ID: d6f9a2c5e8b1
Revises: c5e8f2a9b3d6

The old spelling is intentionally limited to this one-time migration boundary.
All application writers must be stopped before upgrading or downgrading.
"""

import sqlalchemy as sa
from alembic import op

revision = "d6f9a2c5e8b1"
down_revision = "c5e8f2a9b3d6"
branch_labels = None
depends_on = None

_OLD = "hermione"
_NEW = "lucid"


def _has_table(table: str) -> bool:
    return (
        op.get_bind().execute(sa.text("select to_regclass(:table)"), {"table": table}).scalar()
        is not None
    )


def _replace_identity(source: str, target: str) -> None:
    # Names below are constants owned by this migration, never user input.
    for table, suffix in (
        ("procrastinate_jobs", "queue"),
        ("activity_events", "identifier"),
        ("activity_events", "projection"),
    ):
        if _has_table(table):
            op.execute(f"DROP TRIGGER IF EXISTS {source}_activity_{suffix} ON {table}")
    for suffix in ("queue_event", "allocate_id", "project_run"):
        op.execute(f"DROP FUNCTION IF EXISTS {source}_activity_{suffix}()")

    old_task = f"{source}.workers.streams.scheduler_tick"
    new_task = f"{target}.workers.streams.scheduler_tick"
    for table in ("procrastinate_jobs", "procrastinate_periodic_defers"):
        if _has_table(table):
            # A conflicting periodic record raises and rolls back this migration;
            # timestamps, IDs, job args and locks must never be silently discarded.
            op.get_bind().execute(
                sa.text(f"UPDATE {table} SET task_name = :new WHERE task_name = :old"),
                {"old": old_task, "new": new_task},
            )

    if _has_table("activity_events"):
        from lucid.activity.native import NATIVE_SQL

        op.execute(NATIVE_SQL.replace("lucid_activity_", f"{target}_activity_"))


def upgrade() -> None:
    _replace_identity(_OLD, _NEW)


def downgrade() -> None:
    _replace_identity(_NEW, _OLD)
