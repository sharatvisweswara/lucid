"""Tests for stream procrastinate worker tasks."""

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest

from hermione.db import async_session
from hermione.models.knowledge import Stream, StreamKind
from hermione.streams.service import create_stream


async def _make_stream(url, kind=StreamKind.rss, *, enabled=True) -> Stream:
    s = await create_stream(kind=kind, url=url)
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

    assert mock_log.info.called
    mock_log.exception.assert_not_called()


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
