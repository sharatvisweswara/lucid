"""Tests for stream procrastinate worker tasks."""

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from hermione.db import async_session
from hermione.ingest.acquire import AcquiredContent
from hermione.models.knowledge import Stream, StreamKind
from hermione.streams.service import create_stream


async def _make_stream(
    url,
    kind=StreamKind.rss,
    *,
    enabled=True,
    config: dict | None = None,
) -> Stream:
    s = await create_stream(kind=kind, url=url, config=config)
    if not enabled:
        async with async_session() as session:
            stream = await session.get(Stream, s.id)
            stream.enabled = False
            await session.commit()
    return s


# ---------------------------------------------------------------------------
# scheduler_tick
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_scheduler_tick_enqueues_due_streams():
    """scheduler_tick must enqueue a poll job for each enabled stream that is due."""
    from hermione.workers.streams import poll_stream, scheduler_tick

    stream = await _make_stream("https://scheduler-tick.example.com/feed")

    deferred = []

    class _FakeConfigured:
        def __init__(self, lock):
            self._lock = lock

        async def defer_async(self, **kwargs):
            deferred.append(kwargs)

    with patch.object(poll_stream, "configure", return_value=_FakeConfigured("lock")):
        await scheduler_tick(timestamp=int(datetime.now(UTC).timestamp()))

    assert any(kwargs.get("stream_id") == str(stream.id) for kwargs in deferred)


@pytest.mark.asyncio
async def test_scheduler_tick_skips_disabled_streams():
    """Disabled streams must not be enqueued."""
    from hermione.workers.streams import poll_stream, scheduler_tick

    await _make_stream("https://skip-disabled.example.com/feed", enabled=False)

    deferred = []

    class _FakeConfigured:
        def __init__(self, lock):
            self._lock = lock

        async def defer_async(self, **kwargs):
            deferred.append(kwargs)

    with patch.object(poll_stream, "configure", return_value=_FakeConfigured("lock")):
        await scheduler_tick(timestamp=int(datetime.now(UTC).timestamp()))

    # The disabled stream must not appear in deferred
    from hermione.streams.service import get_streams

    disabled = [s for s in await get_streams() if not s.enabled]
    for s in disabled:
        assert not any(kwargs.get("stream_id") == str(s.id) for kwargs in deferred)


@pytest.mark.asyncio
async def test_scheduler_tick_skips_recently_polled():
    """Streams polled within their interval must not be re-enqueued."""
    from sqlalchemy import update

    from hermione.workers.streams import poll_stream, scheduler_tick

    stream = await _make_stream("https://skip-recent.example.com/feed")

    async with async_session() as session:
        await session.execute(
            update(Stream)
            .where(Stream.id == stream.id)
            .values(
                last_polled_at=datetime.now(UTC),
                poll_interval_seconds=3600,
            )
        )
        await session.commit()

    deferred = []

    class _FakeConfigured:
        def __init__(self, lock):
            self._lock = lock

        async def defer_async(self, **kwargs):
            deferred.append(kwargs)

    with patch.object(poll_stream, "configure", return_value=_FakeConfigured("lock")):
        await scheduler_tick(timestamp=int(datetime.now(UTC).timestamp()))

    assert not any(kwargs.get("stream_id") == str(stream.id) for kwargs in deferred)


@pytest.mark.asyncio
async def test_scheduler_tick_ignores_duplicate_queueing_lock_errors():
    """Duplicate queueing-lock errors should be treated as already queued."""
    from hermione.workers.streams import poll_stream, scheduler_tick

    await _make_stream("https://duplicate-queue-lock.example.com/feed")

    class _FakeConfigured:
        async def defer_async(self, **kwargs):
            raise RuntimeError("duplicate queueing lock")

    with (
        patch.object(poll_stream, "configure", return_value=_FakeConfigured()),
        patch("hermione.workers.streams._is_duplicate_queueing_lock", return_value=True),
        patch("hermione.workers.streams.log") as mock_log,
    ):
        await scheduler_tick(timestamp=int(datetime.now(UTC).timestamp()))

    mock_log.error.assert_not_called()


# ---------------------------------------------------------------------------
# poll_stream task
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_poll_stream_calls_poll_rss_stream():
    """poll_stream dispatches to poll_rss_stream for RSS kind."""
    from hermione.workers.streams import poll_stream

    stream = await _make_stream("https://poll-task.example.com/feed")

    with patch("hermione.streams.service.poll_rss_stream", new=AsyncMock()) as mock_rss:
        await poll_stream(stream_id=str(stream.id))

    mock_rss.assert_called_once()


@pytest.mark.asyncio
async def test_poll_stream_unknown_id_logs_and_returns():
    """poll_stream should not raise if the stream no longer exists."""
    from hermione.workers.streams import poll_stream

    await poll_stream(stream_id=str(uuid.uuid4()))  # must not raise


# ---------------------------------------------------------------------------
# ingest_email_message task
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ingest_email_message_processes_attachments():
    """The queued email worker ingests attachments after the parent email document."""
    from hermione.workers.streams import ingest_email_message

    stream = SimpleNamespace(
        id=uuid.uuid4(),
        enabled=True,
        config={"secret_ref": "test-secret", "username": "ada@example.com"},
    )
    raw_rfc822 = b"Subject: Worker Test\n\nBody"
    parent_doc_id = uuid.uuid4()
    acquired = AcquiredContent(
        raw_bytes=b"Body",
        content_type="text/plain",
        title="Worker Test",
        meta={"external_id": "<worker@example.com>", "email_body_source": "plain"},
    )

    class FakeConn:
        async def select(self, mailbox):
            assert mailbox == "INBOX"

        async def uid(self, *args):
            assert args == ("FETCH", "99", "(BODY.PEEK[])")
            marker = f"1 FETCH (UID 99 BODY[] {{{len(raw_rfc822)}}}".encode()
            return SimpleNamespace(result="OK", lines=[marker, bytearray(raw_rfc822), b")"])

        async def logout(self):
            return None

    with (
        patch("hermione.workers.streams.async_session") as sessions,
        patch(
            "hermione.streams.service.resolve_stream_secret",
            new=AsyncMock(return_value="password"),
        ),
        patch(
            "hermione.ingest.streams.imap.connect_imap",
            new=AsyncMock(return_value=FakeConn()),
        ),
        patch(
            "hermione.ingest.streams.imap.acquire_email_message",
            new=AsyncMock(return_value=acquired),
        ),
        patch(
            "hermione.streams.service.ingest_stream_item",
            new=AsyncMock(return_value=parent_doc_id),
        ) as mock_ingest,
        patch(
            "hermione.ingest.service.ingest_email_attachments",
            new=AsyncMock(return_value=[uuid.uuid4()]),
        ) as mock_attachments,
    ):
        sessions.return_value.__aenter__.return_value.get = AsyncMock(return_value=stream)
        await ingest_email_message(
            stream_id=str(stream.id),
            mailbox="INBOX",
            uid=99,
            uidvalidity=123,
        )

    mock_ingest.assert_awaited_once_with(acquired, "email", stream.id, "<worker@example.com>")
    mock_attachments.assert_awaited_once_with(
        raw_rfc822,
        parent_document_id=parent_doc_id,
        parent_meta=acquired.meta,
    )
