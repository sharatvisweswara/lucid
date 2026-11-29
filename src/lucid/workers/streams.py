"""Procrastinate worker tasks for stream polling and email ingestion."""

import contextlib
import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from lucid.activity.recording import lifecycle, observe, outcome, processing, worker_task
from lucid.db import async_session
from lucid.models.knowledge import Stream, StreamKind
from lucid.streams.queue import SyncQueueError, can_sync, enqueue_stream_poll
from lucid.workers import app

log = logging.getLogger(__name__)


def _is_duplicate_queueing_lock(exc: Exception) -> bool:
    """Return whether an enqueue failure is a queueing-lock duplicate.

    Procrastinate's wrap_exceptions converts psycopg.errors.UniqueViolation into
    procrastinate.exceptions.UniqueViolation before it reaches us. For direct
    INSERT violations, procrastinate parses exc.queueing_lock from diag.message_detail.
    For violations raised inside PL/pgSQL (procrastinate_defer_jobs_v1), psycopg
    does not populate diag.constraint_name, so procrastinate leaves both fields None.
    In that case we inspect the original psycopg exception via __context__.
    """
    from procrastinate.exceptions import AlreadyEnqueued
    from procrastinate.exceptions import UniqueViolation as ProcUniqueViolation
    from psycopg.errors import UniqueViolation as PsycopgUniqueViolation

    if isinstance(exc, AlreadyEnqueued):
        return True

    if not isinstance(exc, ProcUniqueViolation):
        return False

    # Happy path: procrastinate parsed the queueing_lock field.
    if exc.queueing_lock is not None:
        return True

    # PL/pgSQL path: constraint_name and queueing_lock are both None because
    # psycopg doesn't populate diag.constraint_name for stored-procedure errors.
    # The original psycopg exception is available via __context__.
    cause = exc.__context__
    if not isinstance(cause, PsycopgUniqueViolation):
        return False

    diag = getattr(cause, "diag", None)
    combined = " ".join(
        filter(
            None,
            [
                str(cause),
                getattr(diag, "message_primary", None) or "",
                getattr(diag, "message_detail", None) or "",
            ],
        )
    ).lower()
    return "queueing_lock" in combined


@app.periodic(cron="* * * * *")
@app.task
async def scheduler_tick(timestamp: int) -> None:
    """Every minute: find streams that are due and enqueue a poll job for each."""
    now = datetime.now(UTC)

    async with async_session() as session:
        result = await session.execute(select(Stream).where(Stream.enabled.is_(True)))
        streams = list(result.scalars().all())

    for stream in streams:
        if stream.kind == StreamKind.plaid and stream.plaid_next_poll_at is not None:
            if now < stream.plaid_next_poll_at:
                continue
        elif stream.last_polled_at is not None:
            elapsed = (now - stream.last_polled_at).total_seconds()
            if elapsed < stream.poll_interval_seconds:
                continue

        try:
            await enqueue_stream_poll(stream)
        except SyncQueueError:
            log.error("failed to enqueue poll job for stream %s", stream.id)

    try:
        from lucid.associations.queue import catch_up

        await catch_up()
    except Exception:
        log.error("Related-document queue catch-up is unavailable")

    try:
        from lucid.activity.service import prune_activity

        await prune_activity()
    except Exception:
        pass


@worker_task(app, name="poll_stream", queue="poll")
async def poll_stream(stream_id: str) -> None:
    """Poll a single stream by dispatching to the appropriate kind handler."""
    sid = uuid.UUID(stream_id)

    async with async_session() as session:
        stream = await session.get(Stream, sid)

    if stream is None:
        async with lifecycle("sync", stream_id=sid):
            outcome(skipped=True, message_key="unavailable")
        log.warning("poll_stream: stream %s not found, skipping", stream_id)
        return

    if not can_sync(stream):
        async with lifecycle("sync", stream_id=sid, source_name=stream.title):
            outcome(skipped=True, message_key="unavailable")
        return

    try:
        if stream.kind == StreamKind.rss:
            from lucid.streams.service import poll_rss_stream

            await poll_rss_stream(stream)
        elif stream.kind == StreamKind.email:
            from lucid.streams.service import poll_email_stream

            await poll_email_stream(stream)
        elif stream.kind == StreamKind.github:
            from lucid.ingest.streams.github import poll_github_stream

            await poll_github_stream(stream)
        elif stream.kind == StreamKind.jira:
            from lucid.ingest.streams.jira import poll_jira_stream

            await poll_jira_stream(stream)
        elif stream.kind == StreamKind.plaid:
            from lucid.ingest.streams.plaid import poll_plaid_stream

            await poll_plaid_stream(stream)
        elif stream.kind == StreamKind.privacy:
            from lucid.ingest.streams.privacy import poll_privacy_stream

            await poll_privacy_stream(stream)
        elif stream.kind == StreamKind.slack:
            from lucid.ingest.streams.slack import poll_slack_stream

            await poll_slack_stream(stream)
        else:
            log.warning("poll_stream: unknown kind %s for stream %s", stream.kind, stream_id)
    except Exception:
        from lucid.streams.service import record_stream_failure

        message = "Sync failed. Check source settings and retry."
        await record_stream_failure(sid, message, threshold=5)
        raise RuntimeError(message) from None


@worker_task(app, name="ingest_email_message", queue="ingest")
@processing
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

    from lucid.ingest.service import ingest_email_attachments
    from lucid.ingest.streams.imap import acquire_email_message, connect_imap
    from lucid.streams.service import (
        disable_stream_immediately,
        ingest_stream_item,
        record_stream_failure,
        resolve_stream_secret,
    )

    sid = uuid.UUID(stream_id)

    async with async_session() as session:
        stream = await session.get(Stream, sid)

    if stream is None:
        outcome(skipped=True, message_key="unavailable")
        log.warning("ingest_email_message: stream %s not found, skipping", stream_id)
        return

    if not stream.enabled:
        outcome(skipped=True, message_key="unavailable")
        log.info("ingest_email_message: stream %s is disabled, skipping", stream_id)
        return

    config = stream.config or {}
    password = await resolve_stream_secret(stream, legacy_account=config.get("username", ""))
    if not password:
        log.error("ingest_email_message: no password for stream %s", stream_id)
        await disable_stream_immediately(sid, "No stored password found")
        return

    try:
        conn = await connect_imap(config, password)
    except PermissionError as exc:
        await disable_stream_immediately(sid, str(exc))
        return
    except Exception as exc:
        log.exception("ingest_email_message: IMAP connect failed for stream %s", stream_id)
        await record_stream_failure(sid, str(exc), threshold=5)
        return

    try:
        await conn.select(mailbox)
        fetch_resp = await conn.uid("FETCH", str(uid), "(INTERNALDATE BODY.PEEK[])")
        if fetch_resp.result != "OK" or len(fetch_resp.lines) < 2:
            outcome(failed=True)
            log.error(
                "ingest_email_message: UID FETCH failed for uid=%d stream=%s result=%r",
                uid,
                stream_id,
                fetch_resp.result,
            )
            return

        raw_rfc822 = fetch_resp.lines[1]
        if not isinstance(raw_rfc822, (bytes, bytearray)):
            outcome(failed=True)
            log.error(
                "ingest_email_message: unexpected RFC822 type %s for uid=%d", type(raw_rfc822), uid
            )
            return

        acquired = await acquire_email_message(
            raw_rfc822=bytes(raw_rfc822),
            stream_id=sid,
            uid=uid,
            uidvalidity=uidvalidity,
        )
        from lucid.ingest.streams.imap import receipt_metadata

        acquired.meta.update(receipt_metadata(fetch_resp.lines, uid))
        external_id: str = acquired.meta["external_id"]

        doc_id = await ingest_stream_item(acquired, "email", sid, external_id)
        await ingest_email_attachments(
            bytes(raw_rfc822),
            parent_document_id=doc_id,
            parent_meta=acquired.meta,
        )

    except Exception:
        outcome(failed=True)
        observe("item_errors")
        log.exception("ingest_email_message: ingest failed for uid=%d stream=%s", uid, stream_id)
    finally:
        with contextlib.suppress(Exception):
            await conn.logout()
