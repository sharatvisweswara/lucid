"""One durable poll path for setup and the periodic scheduler."""

import uuid

from sqlalchemy import text

from lucid.activity.recording import record
from lucid.db import async_session
from lucid.models.knowledge import Stream, StreamKind
from lucid.streams.plaid_scope import production_binding_matches, selected_scope


class SyncQueueError(Exception):
    """A poll could not be durably scheduled; safe to present to the user."""


def scoped_poll_queue(stream: Stream) -> str | None:
    scope = selected_scope()
    if (
        scope
        and stream.kind == StreamKind.plaid
        and (stream.config or {}).get("environment") == scope.environment
        and production_binding_matches(stream, scope.environment)
    ):
        return f"{scope.poll_prefix}{stream.id.hex}"
    return None


def can_sync(stream: Stream) -> bool:
    """Disabled streams and incomplete connector configurations never dispatch."""
    if not stream.enabled:
        return False
    config = stream.config or {}
    if stream.kind == StreamKind.plaid:
        return bool(
            stream.secret_id
            and config.get("account_ids")
            and config.get("item_id")
            and config.get("profile")
            and config.get("environment") in {"sandbox", "production"}
        )
    if stream.kind == StreamKind.privacy:
        return bool(
            stream.secret_id
            and config.get("environment") == "live"
            and config.get("history_start")
        )
    if stream.kind == StreamKind.slack:
        return bool(config.get("channel_ids") and stream.secret_id)
    if stream.kind == StreamKind.email:
        return bool(
            config.get("host")
            and config.get("username")
            and (stream.secret_id or config.get("secret_ref"))
        )
    if stream.kind == StreamKind.github:
        return bool(config.get("repos") and (stream.secret_id or config.get("secret_ref")))
    if stream.kind == StreamKind.jira:
        return bool(
            all(config.get(k) for k in ("site_url", "project", "email"))
            and (stream.secret_id or config.get("secret_ref"))
        )
    return stream.kind == StreamKind.rss and bool(stream.url)


async def enqueue_stream_poll(stream: Stream, *, session=None) -> None:
    """Defer with the scheduler's queueing lock, optionally in the caller transaction.

    A savepoint keeps a duplicate queueing-lock violation from aborting the source
    transaction. Only the stream ID enters job args, never provider credentials.
    """
    from lucid.workers.streams import _is_duplicate_queueing_lock, poll_stream

    if not can_sync(stream):
        await record(
            run_id=str(uuid.uuid4()),
            category="sync",
            status="skipped",
            stage="result",
            stream_id=stream.id,
            source_name=stream.title,
            message_key="unavailable",
        )
        return
    if queue := scoped_poll_queue(stream):
        if session is None:
            async with async_session() as owned, owned.begin():
                return await enqueue_stream_poll(stream, session=owned)
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:name, 0))"),
            {"name": f"enqueue-scoped-plaid:{stream.id}"},
        )
        active = await session.scalar(
            text("""
            SELECT EXISTS(SELECT 1 FROM procrastinate_jobs
              WHERE task_name='poll_stream' AND queueing_lock=:lock AND status IN ('todo','doing'))
            """),
            {"lock": f"poll:{stream.id}"},
        )
        if active:
            return
    try:
        options = {"queueing_lock": f"poll:{stream.id}"}
        if queue:
            options["queue"] = queue
        if session is None:
            await poll_stream.configure(**options).defer_async(stream_id=str(stream.id))
        else:
            async with session.begin_nested():
                connection = await session.connection()
                raw = await connection.get_raw_connection()
                await poll_stream.configure(
                    **options, connection=raw.driver_connection
                ).defer_async(stream_id=str(stream.id))
    except Exception as exc:
        if not _is_duplicate_queueing_lock(exc):
            await record(
                run_id=str(uuid.uuid4()),
                category="sync",
                status="failed",
                stage="result",
                stream_id=stream.id,
                source_name=stream.title,
            )
            raise SyncQueueError(
                "Could not queue the first sync. Check backend queue availability and retry setup."
            ) from None
        await record(
            run_id=str(uuid.uuid4()),
            category="sync",
            status="skipped",
            stage="result",
            stream_id=stream.id,
            source_name=stream.title,
            message_key="duplicate",
        )


async def sync_statuses(streams: list[Stream]) -> dict:
    """Resolve active jobs first, then terminal events against persisted success.

    Retained failed jobs may predate a successful retry or a different poll. Job
    IDs do not order executions, and successful jobs/events may be deleted, so
    compare native terminal-event times with the source's last_success_at too.
    """
    if not streams:
        return {}
    async with async_session() as session:
        rows = await session.execute(
            text("""
                SELECT sources.id::text AS stream_id,
                       sources.last_success_at, sources.last_error,
                       bool_or(jobs.status = 'doing') AS running,
                       bool_or(jobs.status = 'todo') AS queued,
                       bool_or(jobs.status = 'failed') AS has_failure,
                       max(events.at) FILTER (WHERE jobs.status = 'failed') AS failed_at,
                       max(events.at) FILTER (WHERE jobs.status = 'succeeded') AS succeeded_at
                FROM streams AS sources
                LEFT JOIN procrastinate_jobs AS jobs
                  ON jobs.args->>'stream_id' = sources.id::text
                 AND jobs.task_name = 'poll_stream'
                 AND jobs.status IN ('todo', 'doing', 'failed', 'succeeded')
                LEFT JOIN procrastinate_events AS events
                  ON events.job_id = jobs.id AND events.type::text = jobs.status::text
                WHERE sources.id::text = ANY(:ids)
                GROUP BY sources.id
            """),
            {"ids": [str(s.id) for s in streams]},
        )
        history = {row.stream_id: row for row in rows}

    states = {}
    for stream in streams:
        row = history.get(str(stream.id))
        # Listing and queue reads can straddle a worker completion. Read the
        # durable source outcome with its native history, including job cleanup.
        last_error = row.last_error if row is not None else stream.last_error
        success_at = row.last_success_at if row is not None else stream.last_success_at
        if not can_sync(stream):
            state = "failed" if last_error else "disabled"
        elif row is not None and row.running:
            state = "running"
        elif row is not None and row.queued:
            state = "queued"
        elif last_error:
            state = "failed"
        else:
            successes = [
                at for at in (success_at, row.succeeded_at if row else None) if at is not None
            ]
            last_success = max(successes, default=None)
            if (
                row is not None
                and row.has_failure
                and (
                    last_success is None
                    or (row.failed_at is not None and row.failed_at > last_success)
                )
            ):
                state = "failed"
            else:
                state = "completed" if last_success is not None else "idle"
        states[stream.id] = state
    return states
