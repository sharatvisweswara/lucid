"""Shared Activity read service, combining journal with native worker evidence."""

import asyncio
import base64
import binascii
import re
import uuid
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime

from sqlalchemy import func, select, text

from lucid.activity.native import TASK_NAMES
from lucid.activity.recording import CATEGORIES, STATUSES
from lucid.config import settings
from lucid.db import async_session
from lucid.models.knowledge import ActivityEvent

ACTIVITY_READ_SECONDS = 3.0


@asynccontextmanager
async def _read_session():
    async with async_session() as session:
        await session.execute(text("SET LOCAL lock_timeout = '150ms'"))
        await session.execute(text("SET LOCAL statement_timeout = '500ms'"))
        yield session


def cursor_for(identifier: int) -> str:
    return base64.urlsafe_b64encode(f"activity:1:{identifier}".encode()).decode().rstrip("=")


def parse_cursor(cursor: str | None) -> int | None:
    if cursor is None:
        return None
    try:
        if len(cursor) > 100:
            raise ValueError
        raw = base64.b64decode(cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True)
        prefix, version, identifier = raw.decode("ascii").split(":")
        value = int(identifier)
        if prefix != "activity" or version != "1" or not 0 < value < 2**63:
            raise ValueError
        return value
    except (ValueError, UnicodeError, binascii.Error):
        raise ValueError("Invalid activity cursor") from None


def event_dict(event) -> dict:
    return {
        "id": str(event.id),
        "run_id": event.run_id,
        "category": event.category,
        "status": event.status,
        "stage": event.stage,
        "title": event.title,
        "message": event.message,
        "occurred_at": event.occurred_at,
        "duration_ms": event.duration_ms,
        "stream_id": event.stream_id,
        "document_id": event.document_id,
        "source_name": event.source_name,
        "document_title": event.document_title,
        "counts": event.counts,
    }


async def _native_state():
    """Never inspect native args beyond UUID identity; never expose native log/error."""
    async with _read_session() as session:
        worker_status = await session.scalar(
            text("""
            SELECT CASE WHEN EXISTS (SELECT 1 FROM procrastinate_workers
                WHERE last_heartbeat >= clock_timestamp() - :stale * interval '1 second')
            THEN 'online' ELSE 'offline' END
        """),
            {"stale": settings.worker_stale_seconds},
        )
        rows = await session.execute(
            text("""
            SELECT j.id, j.status::text, j.task_name,
                CASE WHEN j.args->>'stream_id' ~* :uuid THEN j.args->>'stream_id' END AS stream_id,
                CASE WHEN j.args->>'document_id' ~* :uuid
                     THEN j.args->>'document_id' END AS document_id,
                (w.last_heartbeat >= clock_timestamp() - :stale * interval '1 second') AS live,
                coalesce(e.at, j.scheduled_at, clock_timestamp()) AS at,
                e.transition_at
            FROM procrastinate_jobs j
            LEFT JOIN procrastinate_workers w ON j.worker_id = w.id
            LEFT JOIN LATERAL (
                SELECT max(at) AS at,
                    max(at) FILTER (WHERE type IN ('deferred', 'started',
                        'deferred_for_retry', 'retried')) AS transition_at
                FROM procrastinate_events WHERE job_id = j.id
            ) e ON true
            WHERE j.task_name = ANY(:tasks) AND j.status IN ('todo', 'doing')
            ORDER BY j.id DESC LIMIT 50
        """),
            {
                "tasks": list(TASK_NAMES),
                "stale": settings.worker_stale_seconds,
                "uuid": r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
            },
        )
        return worker_status, list(rows)


async def _current_events(jobs):
    # One indexed projection join for all current jobs and direct leases.
    async with _read_session() as session:
        result = await session.execute(
            text("""
            WITH selected AS (
                (SELECT run_id FROM activity_runs WHERE run_id = ANY(:roots))
                UNION
                (SELECT run_id FROM activity_runs WHERE NOT terminal
                    AND (job_id = ANY(:ids) OR job_id IS NULL)
                 ORDER BY latest_event_id DESC LIMIT 100)
            )
            SELECT e.*, r.terminal, r.lease_until > clock_timestamp() AS lease_live
            FROM selected JOIN activity_runs r USING (run_id)
            JOIN activity_events e ON e.id = r.latest_event_id
            ORDER BY e.id DESC
        """),
            {"ids": [job.id for job in jobs], "roots": [f"job:{job.id}" for job in jobs]},
        )
        entries = list(result.mappings())
    by_job = {}
    native_by_id = {job.id: job for job in jobs}
    closed_jobs = set()
    active = []
    for event in entries:
        if event["job_id"] is None:
            entry = event_dict(type("Event", (), dict(event))())
            if event["category"] == "scheduled_ai":
                # Schedule transitions and their journal event commit together.
                # Only the schedule runner can classify an abandoned attempt.
                if not event["terminal"] and event["status"] in ("queued", "running"):
                    active.append(entry)
                continue
            entry["status"] = "running" if event["lease_live"] else "interrupted"
            if not event["lease_live"]:
                entry["message"] = (
                    "Inline work has no fresh liveness lease; its outcome is unknown."
                )
            active.append(entry)
        else:
            job = native_by_id[event["job_id"]]
            # Native retry/start evidence newer than a terminal application
            # result wins even when fail-open queue telemetry missed reopening.
            if job.transition_at is not None and event["occurred_at"] < job.transition_at:
                continue
            if (
                event["terminal"]
                and event["run_id"] == f"job:{event['job_id']}"
                and event["status"] != "interrupted"
            ):
                closed_jobs.add(event["job_id"])
            else:
                by_job.setdefault(event["job_id"], event)
    for job in jobs:
        if job.id in closed_jobs:
            continue
        event = by_job.get(job.id)
        status = "queued" if job.status == "todo" else "running" if job.live else "interrupted"
        if event and event["terminal"] and event["status"] == "interrupted":
            status = "interrupted"
        if event:
            entry = event_dict(type("Event", (), dict(event))())
            entry["status"] = status
        else:
            entry = dict(
                id=f"native:{job.id}",
                run_id=f"job:{job.id}",
                category="sync" if job.task_name == "poll_stream" else "processing",
                status=status,
                stage="queue" if status == "queued" else "worker",
                title="Queued work" if status == "queued" else "Worker job",
                message="Current native queue state; journal stages are unavailable.",
                occurred_at=job.at,
                duration_ms=None,
                stream_id=job.stream_id,
                document_id=job.document_id,
                source_name=None,
                document_title=None,
                counts={},
            )
        if status == "interrupted":
            entry["message"] = (
                "Application outcome is unconfirmed; check worker availability before retrying."
                if job.live
                else "Worker heartbeat is missing or stale; outcome is unknown."
            )
        active.append(entry)
    return sorted(active, key=lambda e: e["occurred_at"], reverse=True)[:50]


async def _reconcile_orphans():
    """Bounded indexed projection lookup; absence of liveness never proves success.

    Atomic INSERT..SELECT rechecks the projection to avoid duplicate reconciliation
    by concurrent readers. Native worker state, not the feed's latest-50 window,
    decides whether a job is abandoned.
    """
    async with _read_session() as session:
        await session.execute(text("SET LOCAL statement_timeout = '500ms'"))
        await session.execute(text("SET LOCAL lock_timeout = '150ms'"))
        await session.execute(text("SELECT pg_advisory_xact_lock(7429385012983)"))
        await session.execute(
            text("""
            INSERT INTO activity_events(run_id, parent_run_id, job_id, category, status,
                stage, title, message, stream_id, document_id, source_name, document_title, counts)
            SELECT e.run_id, e.parent_run_id, e.job_id, e.category, 'interrupted', 'result',
                'Work interrupted', 'Liveness expired; outcome unknown. Check the worker.',
                e.stream_id, e.document_id, e.source_name, e.document_title, '{}'::jsonb
            FROM activity_runs r JOIN activity_events e ON e.id = r.latest_event_id
            WHERE r.run_id IN (
                SELECT candidate.run_id FROM activity_runs candidate
                LEFT JOIN procrastinate_jobs j ON j.id = candidate.job_id
                LEFT JOIN procrastinate_workers w ON w.id = j.worker_id
                WHERE NOT candidate.terminal AND NOT EXISTS (
                    SELECT 1 FROM activity_events scheduled
                    WHERE scheduled.id=candidate.latest_event_id
                      AND scheduled.category='scheduled_ai'
                ) AND
                    CASE WHEN candidate.job_id IS NULL
                        THEN coalesce(candidate.lease_until, candidate.updated_at
                            + :stale * interval '1 second') < clock_timestamp()
                        ELSE candidate.updated_at < clock_timestamp()
                            - :stale * interval '1 second'
                            AND (j.id IS NULL OR j.status NOT IN ('todo', 'doing')
                                 OR (j.status = 'doing' AND (w.id IS NULL OR w.last_heartbeat
                                     < clock_timestamp() - :stale * interval '1 second')))
                    END
                ORDER BY candidate.updated_at LIMIT 50
                FOR UPDATE OF candidate SKIP LOCKED
            ) AND NOT r.terminal
        """),
            {"stale": settings.worker_stale_seconds},
        )
        await session.commit()


async def prune_activity() -> int:
    """Delete at most 1000 expired rows per invocation (30 days / 50,000 IDs)."""
    async with _read_session() as session:
        result = await session.execute(
            text("""
            DELETE FROM activity_events WHERE id IN (
                SELECT old.id FROM (
                    (SELECT e.id FROM activity_events e
                     WHERE e.id <= (SELECT coalesce(max(id), 0) - 50000 FROM activity_events)
                       AND NOT EXISTS (SELECT 1 FROM activity_runs r
                           WHERE r.latest_event_id = e.id AND NOT r.terminal)
                     ORDER BY e.id LIMIT 1000)
                    UNION
                    (SELECT e.id FROM activity_events e
                     WHERE e.occurred_at < clock_timestamp() - interval '30 days'
                       AND NOT EXISTS (SELECT 1 FROM activity_runs r
                           WHERE r.latest_event_id = e.id AND NOT r.terminal)
                     ORDER BY e.occurred_at LIMIT 1000)
                ) old ORDER BY old.id LIMIT 1000
            ) RETURNING id
        """)
        )
        count = len(result.all())
        await session.commit()
        return count


async def list_activity(*, limit=50, before=None, category=None, status=None, run_id=None) -> dict:
    async with asyncio.timeout(ACTIVITY_READ_SECONDS):
        return await _list_activity(
            limit=limit, before=before, category=category, status=status, run_id=run_id
        )


async def _list_activity(
    *, limit=50, before=None, category=None, status=None, run_id=None
) -> dict:
    if not 1 <= limit <= 100:
        raise ValueError("Activity limit must be between 1 and 100")
    if category is not None and category not in CATEGORIES:
        raise ValueError("Invalid activity category")
    if status is not None and status not in STATUSES:
        raise ValueError("Invalid activity status")
    if run_id is not None:
        if not isinstance(run_id, str) or len(run_id) > 100:
            raise ValueError("Invalid activity run ID")
        try:
            if not re.fullmatch(r"job:[1-9][0-9]{0,18}", run_id):
                uuid.UUID(run_id)
            elif int(run_id[4:]) >= 2**63:
                raise ValueError
        except (ValueError, AttributeError):
            raise ValueError("Invalid activity run ID") from None
    cursor = parse_cursor(before)
    # Native state is required to distinguish idle from unavailable. The HTTP
    # adapter sanitizes failures into 503 so clients retain a visibly stale feed.
    worker_status, jobs = await _native_state()
    if worker_status != "unknown":
        with suppress(Exception):
            await _reconcile_orphans()
    active = await _current_events(jobs)
    if category == "scheduled_ai":
        # The general and bank workers cannot consume scheduled jobs. Verify
        # both native subscribers advertised by the schedule service's DB session.
        async with _read_session() as session:
            worker_status = await session.scalar(
                text("""
                SELECT CASE WHEN EXISTS (
                    SELECT FROM pg_stat_activity p
                    JOIN procrastinate_workers d ON d.id::text=split_part(p.application_name,':',2)
                    JOIN procrastinate_workers e ON e.id::text=split_part(p.application_name,':',3)
                    WHERE p.datname=current_database()
                      AND p.application_name LIKE 'lucid-schedules:%'
                      AND least(d.last_heartbeat,e.last_heartbeat) >=
                          clock_timestamp() - :stale * interval '1 second'
                ) THEN 'online' ELSE 'offline' END
            """),
                {"stale": settings.worker_stale_seconds},
            )
    query = select(ActivityEvent).order_by(ActivityEvent.id.desc()).limit(limit + 1)
    if cursor is not None:
        query = query.where(ActivityEvent.id < cursor)
    if category:
        query = query.where(ActivityEvent.category == category)
    if status:
        query = query.where(ActivityEvent.status == status)
    if run_id:
        from sqlalchemy import or_

        query = query.where(
            or_(ActivityEvent.run_id == run_id, ActivityEvent.parent_run_id == run_id)
        )
    async with _read_session() as session:
        events = list((await session.scalars(query)).all())
        history_started = await session.scalar(select(func.min(ActivityEvent.occurred_at)))
    return dict(
        items=[event_dict(event) for event in events[:limit]],
        next_cursor=cursor_for(events[limit - 1].id) if len(events) > limit else None,
        active=active,
        observed_at=datetime.now(UTC),
        history_started_at=history_started,
        worker_status=worker_status,
    )
