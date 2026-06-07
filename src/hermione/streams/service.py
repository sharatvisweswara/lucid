"""Stream service — CRUD and ingest helpers for RSS/email streams."""

import logging
import re
import uuid

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from hermione.db import async_session
from hermione.ingest.acquire import AcquiredContent
from hermione.ingest.service import ingest_and_process
from hermione.models.knowledge import Document, DocumentStatus, Stream, StreamKind

log = logging.getLogger(__name__)

# Strips anything after AUTH/LOGIN/PLAIN keywords (to remove credentials from error strings)
_AUTH_PATTERN = re.compile(r"(?i)\b(auth|login|plain)\b.*", re.DOTALL)
# Strips base64-looking blobs (≥40 chars of base64 alphabet)
_BASE64_PATTERN = re.compile(r"[A-Za-z0-9+/=]{40,}")


def _sanitize_error(error: str) -> str:
    """Remove credentials and base64 blobs from error messages before storing."""
    sanitized = _AUTH_PATTERN.sub("[redacted]", error)
    sanitized = _BASE64_PATTERN.sub("[redacted]", sanitized)
    return sanitized[:2000]


async def ingest_stream_item(
    acquired: AcquiredContent,
    source_name: str,
    stream_id: uuid.UUID,
    external_id: str,
) -> uuid.UUID:
    """Ingest a stream item, deduplicating by (stream_id, external_id).

    Pre-flight check: if the document already exists for this (stream_id, external_id) pair,
    return its id immediately without calling ingest_and_process.

    After ingest, patches stream_id/external_id unconditionally (even on failed status)
    so the item is not re-ingested on the next poll.
    """
    async with async_session() as session:
        result = await session.execute(
            select(Document.id).where(
                Document.stream_id == stream_id,
                Document.external_id == external_id,
            )
        )
        existing_id = result.scalar_one_or_none()
        if existing_id is not None:
            return existing_id

    doc_id, _status = await ingest_and_process(acquired, source_name)

    try:
        async with async_session() as session:
            await session.execute(
                update(Document)
                .where(Document.id == doc_id)
                .values(stream_id=stream_id, external_id=external_id)
            )
            await session.commit()
    except IntegrityError:
        # Race condition: another worker tagged the same (stream_id, external_id) between
        # our pre-flight check and our patch. Return the existing document.
        async with async_session() as session:
            result = await session.execute(
                select(Document.id).where(
                    Document.stream_id == stream_id,
                    Document.external_id == external_id,
                )
            )
            existing_id = result.scalar_one_or_none()
            if existing_id is not None:
                return existing_id

    return doc_id


async def create_stream(
    kind: StreamKind,
    url: str,
    title: str | None = None,
    config: dict | None = None,
    poll_interval_seconds: int | None = None,
) -> Stream:
    """Create a new stream subscription. Raises IntegrityError if (kind, url) already exists."""
    from hermione.config import settings

    interval = poll_interval_seconds or settings.stream_poll_interval_seconds

    async with async_session() as session:
        stream = Stream(
            kind=kind,
            url=url,
            title=title,
            config=config,
            poll_interval_seconds=interval,
        )
        session.add(stream)
        await session.commit()
        await session.refresh(stream)
        return stream


async def get_streams(
    kind: StreamKind | None = None,
    enabled_only: bool = False,
) -> list[Stream]:
    """Return all streams, optionally filtered by kind and/or enabled status."""
    async with async_session() as session:
        stmt = select(Stream)
        if kind is not None:
            stmt = stmt.where(Stream.kind == kind)
        if enabled_only:
            stmt = stmt.where(Stream.enabled.is_(True))
        result = await session.execute(stmt)
        streams = list(result.scalars().all())
        # Detach from session so callers can use attributes freely
        for s in streams:
            await session.refresh(s)
        return streams


async def delete_stream(stream_id: uuid.UUID) -> None:
    """Delete a stream by id. Documents are retained but unlinked (stream_id → NULL)."""
    async with async_session() as session:
        stream = await session.get(Stream, stream_id)
        if stream is not None:
            await session.delete(stream)
            await session.commit()


async def reset_stream_cursor(stream_id: uuid.UUID) -> None:
    """Clear the ETag/Last-Modified/UID cursor for a stream."""
    async with async_session() as session:
        await session.execute(
            update(Stream).where(Stream.id == stream_id).values(cursor=None)
        )
        await session.commit()


async def update_stream_cursor(stream_id: uuid.UUID, cursor: dict) -> None:
    """Persist a new cursor dict for a stream."""
    async with async_session() as session:
        await session.execute(
            update(Stream).where(Stream.id == stream_id).values(cursor=cursor)
        )
        await session.commit()


async def record_stream_failure(
    stream_id: uuid.UUID,
    error: str,
    threshold: int,
) -> None:
    """Increment consecutive_failures and store sanitized error.

    At or above threshold, the stream is disabled.
    Only call for transport-level errors, not per-entry content failures.
    """
    sanitized = _sanitize_error(error)

    async with async_session() as session:
        stream = await session.get(Stream, stream_id)
        if stream is None:
            return

        stream.consecutive_failures += 1
        stream.last_error = sanitized

        if stream.consecutive_failures >= threshold:
            stream.enabled = False
            log.warning(
                "stream %s disabled after %d failures: %s",
                stream_id,
                stream.consecutive_failures,
                sanitized[:120],
            )

        await session.commit()


async def record_stream_success(stream_id: uuid.UUID) -> None:
    """Reset failure counter and update last_success_at on a successful poll."""
    from datetime import datetime, timezone

    async with async_session() as session:
        await session.execute(
            update(Stream)
            .where(Stream.id == stream_id)
            .values(
                consecutive_failures=0,
                last_error=None,
                last_success_at=datetime.now(timezone.utc),
                last_polled_at=datetime.now(timezone.utc),
            )
        )
        await session.commit()


async def poll_rss_stream(stream: Stream) -> None:
    """Poll an RSS stream, ingest new entries, and advance the cursor.

    Ingest is synchronous (no separate queue) — the ETag cursor is advanced only after
    all entries have been tagged, preventing re-ingestion on crash/restart.
    """
    from datetime import datetime, timezone

    from hermione.ingest.streams.rss import (
        acquire_rss_entry,
        fetch_feed,
        rss_entry_external_id,
    )

    cursor = stream.cursor or {}
    etag = cursor.get("etag")
    last_modified = cursor.get("last_modified")

    try:
        entries, new_etag, new_last_modified, not_modified = await fetch_feed(
            stream.url,
            etag=etag,
            last_modified=last_modified,
        )
    except Exception as exc:
        log.exception("feed fetch failed for stream %s", stream.id)
        await record_stream_failure(stream.id, str(exc), threshold=5)
        return

    if not_modified:
        async with async_session() as session:
            await session.execute(
                update(Stream)
                .where(Stream.id == stream.id)
                .values(last_polled_at=datetime.now(timezone.utc))
            )
            await session.commit()
        return

    for entry in entries:
        external_id = rss_entry_external_id(entry)
        if external_id is None:
            log.debug("stream %s: skipping entry with no stable id", stream.id)
            continue

        try:
            acquired = await acquire_rss_entry(entry, stream)
        except Exception:
            log.exception("stream %s: acquire failed for entry %s", stream.id, external_id)
            continue

        try:
            await ingest_stream_item(acquired, "rss", stream.id, external_id)
        except Exception:
            log.exception("stream %s: ingest failed for entry %s", stream.id, external_id)

    # Advance cursor only after all entries are processed
    new_cursor = dict(cursor)
    if new_etag is not None:
        new_cursor["etag"] = new_etag
    if new_last_modified is not None:
        new_cursor["last_modified"] = new_last_modified

    await update_stream_cursor(stream.id, new_cursor)
    await record_stream_success(stream.id)
