"""One durable poll path for setup and the periodic scheduler."""

from sqlalchemy import text

from hermione.db import async_session
from hermione.models.knowledge import Stream, StreamKind


class SyncQueueError(Exception):
    """A poll could not be durably scheduled; safe to present to the user."""


def can_sync(stream: Stream) -> bool:
    """Disabled streams and incomplete connector configurations never dispatch."""
    if not stream.enabled:
        return False
    config = stream.config or {}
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
    from hermione.workers.streams import _is_duplicate_queueing_lock, poll_stream

    if not can_sync(stream):
        return
    try:
        if session is None:
            await poll_stream.configure(queueing_lock=f"poll:{stream.id}").defer_async(
                stream_id=str(stream.id)
            )
        else:
            async with session.begin_nested():
                connection = await session.connection()
                raw = await connection.get_raw_connection()
                await poll_stream.configure(
                    queueing_lock=f"poll:{stream.id}", connection=raw.driver_connection
                ).defer_async(stream_id=str(stream.id))
    except Exception as exc:
        if not _is_duplicate_queueing_lock(exc):
            raise SyncQueueError(
                "Could not queue the first sync. Check backend queue availability and retry setup."
            ) from None


async def sync_statuses(streams: list[Stream]) -> dict:
    """Read native queue status in one query; finished jobs may already be deleted."""
    if not streams:
        return {}
    async with async_session() as session:
        rows = await session.execute(
            text("""
                SELECT args->>'stream_id' AS stream_id, status::text AS status
                FROM procrastinate_jobs
                WHERE task_name = 'poll_stream'
                  AND args->>'stream_id' = ANY(:ids)
                  AND status IN ('todo', 'doing', 'failed')
                ORDER BY id
            """),
            {"ids": [str(s.id) for s in streams]},
        )
        states = {}
        for row in rows:
            state = {"todo": "queued", "doing": "running", "failed": "failed"}[row.status]
            if states.get(row.stream_id) != "running":
                states[row.stream_id] = state
    return {
        s.id: (
            ("failed" if s.last_error else "disabled")
            if not can_sync(s)
            else states.get(str(s.id))
            or ("failed" if s.last_error else "completed" if s.last_success_at else "idle")
        )
        for s in streams
    }
