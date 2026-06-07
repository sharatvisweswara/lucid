"""Procrastinate worker tasks for stream polling and email ingestion."""

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from hermione.db import async_session
from hermione.models.knowledge import Stream, StreamKind
from hermione.workers import app

log = logging.getLogger(__name__)


@app.periodic(cron="* * * * *")
@app.task
async def scheduler_tick(timestamp: int) -> None:
    """Every minute: find streams that are due and enqueue a poll job for each."""
    now = datetime.now(timezone.utc)

    async with async_session() as session:
        result = await session.execute(select(Stream).where(Stream.enabled.is_(True)))
        streams = list(result.scalars().all())

    for stream in streams:
        if stream.last_polled_at is not None:
            elapsed = (now - stream.last_polled_at).total_seconds()
            if elapsed < stream.poll_interval_seconds:
                continue

        try:
            await poll_stream.configure(
                queueing_lock=f"poll:{stream.id}"
            ).defer_async(stream_id=str(stream.id))
        except Exception:
            log.exception("failed to enqueue poll job for stream %s", stream.id)


@app.task(name="poll_stream", queue="poll")
async def poll_stream(stream_id: str) -> None:
    """Poll a single stream by dispatching to the appropriate kind handler."""
    sid = uuid.UUID(stream_id)

    async with async_session() as session:
        stream = await session.get(Stream, sid)

    if stream is None:
        log.warning("poll_stream: stream %s not found, skipping", stream_id)
        return

    if stream.kind == StreamKind.rss:
        from hermione.streams.service import poll_rss_stream

        await poll_rss_stream(stream)
    elif stream.kind == StreamKind.email:
        # Email poll is implemented in Phase 6; log and skip for now.
        log.info("poll_stream: email polling not yet implemented for stream %s", stream_id)
    else:
        log.warning("poll_stream: unknown kind %s for stream %s", stream.kind, stream_id)


@app.task(name="ingest_email_message", queue="ingest")
async def ingest_email_message(
    stream_id: str,
    mailbox: str,
    uid: int,
    uidvalidity: int,
) -> None:
    """Ingest a single email message by re-fetching it from IMAP at execution time.

    No file path is stored in the job args — the UID is re-fetched via IMAP when the task
    executes, preventing data loss on worker restart or /tmp eviction.
    Implemented fully in Phase 6 (IMAP acquire adapter).
    """
    log.info(
        "ingest_email_message: stream=%s mailbox=%s uid=%d uidvalidity=%d",
        stream_id,
        mailbox,
        uid,
        uidvalidity,
    )
    # Phase 6 fills in the full IMAP re-fetch and ingest logic here.
