"""Operational schedule events contain only public state and aggregate counts."""

from lucid.models.knowledge import ActivityEvent


async def emit_run_activity(session, run, status):
    session.add(
        ActivityEvent(
            run_id=str(run.id),
            category="scheduled_ai",
            status=status,
            stage="execution" if status in ("queued", "running") else "result",
            title="Scheduled AI",
            message=f"Scheduled AI run {status}.",
            counts={
                k: v
                for k, v in (run.coverage or {}).items()
                if k in {"eligible_count", "reviewed_count", "skipped_count"}
                and type(v) is int
                and v >= 0
            },
        )
    )
