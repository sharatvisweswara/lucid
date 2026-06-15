"""Tests for stream service — ingest_stream_item, create_stream, record_stream_failure."""

import uuid
from email import message_from_bytes
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from hermione.db import async_session
from hermione.ingest.acquire import AcquiredContent
from hermione.models.knowledge import (
    Document,
    DocumentStatus,
    Source,
    Stream,
    StreamKind,
    TriageDisposition,
)
from hermione.streams.service import (
    create_stream,
    delete_stream,
    get_streams,
    ingest_stream_item,
    record_stream_failure,
    reset_stream_cursor,
)


async def _seed_source(name: str) -> int:
    async with async_session() as session:
        result = await session.execute(select(Source).where(Source.name == name))
        src = result.scalar_one_or_none()
        if src is None:
            src = Source(name=name)
            session.add(src)
            await session.commit()
            await session.refresh(src)
        return src.id


async def _make_stream(kind=StreamKind.rss, url="https://feed.example.com/rss") -> Stream:
    return await create_stream(kind=kind, url=url, title="Test")


_ACQUIRED = AcquiredContent(
    raw_bytes=b"hello world",
    content_type="text/plain",
    title="Test Article",
    meta={"url": "https://example.com/1"},
)


# ---------------------------------------------------------------------------
# ingest_stream_item
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ingest_stream_item_sets_stream_fields():
    await _seed_source("rss")
    stream = await _make_stream()
    external_id = "entry-001"
    doc_uuid = uuid.uuid4()

    async with async_session() as session:
        src = (await session.execute(select(Source).where(Source.name == "rss"))).scalar_one()
        session.add(
            Document(
                id=doc_uuid,
                title="pre-created",
                content_type="text/plain",
                source_id=src.id,
                status=DocumentStatus.ready,
            )
        )
        await session.commit()

    with patch(
        "hermione.streams.service.ingest_and_process",
        new=AsyncMock(return_value=(doc_uuid, DocumentStatus.ready)),
    ) as mock_ingest:
        returned_id = await ingest_stream_item(_ACQUIRED, "rss", stream.id, external_id)

    mock_ingest.assert_called_once()
    assert returned_id == doc_uuid

    async with async_session() as session:
        doc = await session.get(Document, doc_uuid)
        assert doc is not None
        assert doc.stream_id == stream.id
        assert doc.external_id == external_id


@pytest.mark.asyncio
async def test_ingest_stream_item_patches_even_on_failed_status():
    """stream_id/external_id must be set unconditionally, even when pipeline fails."""
    await _seed_source("rss")
    stream = await _make_stream(url="https://feed2.example.com/rss")
    external_id = "entry-002"
    doc_uuid = uuid.uuid4()

    async with async_session() as session:
        src_result = await session.execute(select(Source).where(Source.name == "rss"))
        src = src_result.scalar_one()
        doc = Document(
            id=doc_uuid,
            title="Failed doc",
            content_type="text/plain",
            source_id=src.id,
            status=DocumentStatus.failed,
        )
        session.add(doc)
        await session.commit()

    with patch(
        "hermione.streams.service.ingest_and_process",
        new=AsyncMock(return_value=(doc_uuid, DocumentStatus.failed)),
    ):
        returned_id = await ingest_stream_item(_ACQUIRED, "rss", stream.id, external_id)

    assert returned_id == doc_uuid

    async with async_session() as session:
        doc = await session.get(Document, doc_uuid)
        assert doc.stream_id == stream.id
        assert doc.external_id == external_id


@pytest.mark.asyncio
async def test_triage_and_ingest_processes_email_attachments():
    from hermione.streams.service import _triage_and_ingest

    stream = await create_stream(kind=StreamKind.email, url="imap://mail.example.com")
    doc_uuid = uuid.uuid4()
    raw_rfc822 = b"Subject: Test\n\nBody"
    acquired = AcquiredContent(
        raw_bytes=b"Body",
        content_type="text/plain",
        title="Test",
        meta={"external_id": "<msg@example.com>", "email_body_source": "plain"},
    )
    triage_result = SimpleNamespace(
        disposition=TriageDisposition.indexed,
        decided_by_rule="test",
        scores={},
        labels=[],
        classifier_version="test",
    )

    with (
        patch(
            "hermione.streams.service.ingest_stream_item",
            new=AsyncMock(return_value=doc_uuid),
        ) as mock_ingest,
        patch(
            "hermione.streams.service.ingest_email_attachments",
            new=AsyncMock(return_value=[uuid.uuid4()]),
        ) as mock_attachments,
    ):
        await _triage_and_ingest(
            msg=message_from_bytes(raw_rfc822),
            raw_rfc822=raw_rfc822,
            stream=stream,
            mailbox="INBOX",
            uid=10,
            uidvalidity=20,
            external_id="<msg@example.com>",
            triage_cfg=None,
            triage_email_message=AsyncMock(return_value=triage_result),
            write_ledger_entry=AsyncMock(return_value=123),
            update_ledger_document_id=AsyncMock(),
            acquire_email_message=AsyncMock(return_value=acquired),
            policy_version="test",
        )

    mock_ingest.assert_awaited_once_with(acquired, "email", stream.id, "<msg@example.com>")
    mock_attachments.assert_awaited_once_with(
        raw_rfc822,
        parent_document_id=doc_uuid,
        parent_meta=acquired.meta,
    )


@pytest.mark.asyncio
async def test_ingest_stream_item_dedup_skips_pipeline():
    """Pre-flight dedup: if (stream_id, external_id) exists, return early without ingesting."""
    await _seed_source("rss")
    stream = await _make_stream(url="https://feed3.example.com/rss")
    external_id = "entry-003"
    doc_uuid = uuid.uuid4()

    async with async_session() as session:
        src = (await session.execute(select(Source).where(Source.name == "rss"))).scalar_one()
        session.add(
            Document(
                id=doc_uuid,
                title="dedup-doc",
                content_type="text/plain",
                source_id=src.id,
                status=DocumentStatus.ready,
                stream_id=stream.id,
                external_id=external_id,
            )
        )
        await session.commit()

    # With the (stream_id, external_id) already present, ingest_stream_item must
    # short-circuit via the pre-flight SELECT and not call ingest_and_process at all.
    with patch(
        "hermione.streams.service.ingest_and_process",
        new=AsyncMock(return_value=(uuid.uuid4(), DocumentStatus.ready)),
    ) as mock_ingest:
        returned_id = await ingest_stream_item(_ACQUIRED, "rss", stream.id, external_id)

    mock_ingest.assert_not_called()
    assert returned_id == doc_uuid


# ---------------------------------------------------------------------------
# create_stream / get_streams / delete_stream
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_stream_basic():
    stream = await create_stream(kind=StreamKind.rss, url="https://new.example.com/feed")
    assert stream.id is not None
    assert stream.kind == StreamKind.rss
    assert stream.enabled is True
    assert stream.consecutive_failures == 0


@pytest.mark.asyncio
async def test_get_streams_returns_all():
    await create_stream(kind=StreamKind.rss, url="https://a.example.com/feed")
    await create_stream(kind=StreamKind.rss, url="https://b.example.com/feed")
    streams = await get_streams()
    assert len(streams) >= 2


@pytest.mark.asyncio
async def test_get_streams_filters_by_kind():
    await create_stream(kind=StreamKind.rss, url="https://rss.example.com/feed")
    await create_stream(kind=StreamKind.email, url="imap://mail.example.com")
    rss_streams = await get_streams(kind=StreamKind.rss)
    assert all(s.kind == StreamKind.rss for s in rss_streams)


@pytest.mark.asyncio
async def test_delete_stream():
    stream = await create_stream(kind=StreamKind.rss, url="https://del2.example.com/feed")
    await delete_stream(stream.id)
    streams = await get_streams()
    assert not any(s.id == stream.id for s in streams)


# ---------------------------------------------------------------------------
# record_stream_failure
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_record_stream_failure_increments_counter():
    stream = await create_stream(kind=StreamKind.rss, url="https://fail.example.com/feed")
    await record_stream_failure(stream.id, "connect timeout", threshold=5)

    async with async_session() as session:
        s = await session.get(Stream, stream.id)
        assert s.consecutive_failures == 1
        assert s.enabled is True
        assert "connect timeout" in (s.last_error or "")


@pytest.mark.asyncio
async def test_record_stream_failure_disables_at_threshold():
    stream = await create_stream(kind=StreamKind.rss, url="https://fail2.example.com/feed")

    for _ in range(3):
        await record_stream_failure(stream.id, "DNS error", threshold=3)

    async with async_session() as session:
        s = await session.get(Stream, stream.id)
        assert s.consecutive_failures == 3
        assert s.enabled is False


@pytest.mark.asyncio
async def test_record_stream_failure_sanitizes_auth_tokens():
    """Credentials in error strings must not be stored."""
    stream = await create_stream(kind=StreamKind.rss, url="https://fail3.example.com/feed")
    error = "LOGIN user secretpassword failed: Bad credentials"
    await record_stream_failure(stream.id, error, threshold=5)

    async with async_session() as session:
        s = await session.get(Stream, stream.id)
        assert "secretpassword" not in (s.last_error or "")


# ---------------------------------------------------------------------------
# reset_stream_cursor
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reset_stream_cursor():
    stream = await create_stream(kind=StreamKind.rss, url="https://cursor.example.com/feed")

    async with async_session() as session:
        s = await session.get(Stream, stream.id)
        s.cursor = {"etag": "W/abc", "last_modified": "Mon, 01 Jan 2024 00:00:00 GMT"}
        await session.commit()

    await reset_stream_cursor(stream.id)

    async with async_session() as session:
        s = await session.get(Stream, stream.id)
        assert s.cursor is None
