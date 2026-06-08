"""Model-level tests for streams table and document dedup columns."""

import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from hermione.db import async_session
from hermione.models.knowledge import Document, DocumentStatus, Source, Stream, StreamKind


async def _make_source(session, name: str) -> int:
    result = await session.execute(select(Source).where(Source.name == name))
    src = result.scalar_one_or_none()
    if src is None:
        src = Source(name=name)
        session.add(src)
        await session.flush()
    return src.id


async def _make_document(session, source_id: int, stream_id=None, external_id=None):
    doc = Document(
        title="Test doc",
        content_type="text/plain",
        source_id=source_id,
        status=DocumentStatus.ready,
        stream_id=stream_id,
        external_id=external_id,
    )
    session.add(doc)
    await session.flush()
    return doc


async def test_stream_create():
    async with async_session() as session:
        stream = Stream(
            kind=StreamKind.rss,
            url="https://example.com/feed.xml",
            title="Example Feed",
        )
        session.add(stream)
        await session.commit()

    async with async_session() as session:
        result = await session.execute(
            select(Stream).where(Stream.url == "https://example.com/feed.xml")
        )
        fetched = result.scalar_one()
        assert fetched.kind == StreamKind.rss
        assert fetched.title == "Example Feed"
        assert fetched.enabled is True
        assert fetched.consecutive_failures == 0


async def test_stream_unique_kind_url():
    async with async_session() as session:
        session.add(Stream(kind=StreamKind.rss, url="https://dup.example.com/feed"))
        await session.commit()

    async with async_session() as session:
        session.add(Stream(kind=StreamKind.rss, url="https://dup.example.com/feed"))
        with pytest.raises(IntegrityError):
            await session.commit()


async def test_stream_same_url_different_kind_allowed():
    async with async_session() as session:
        session.add(Stream(kind=StreamKind.rss, url="https://multi.example.com/"))
        session.add(Stream(kind=StreamKind.email, url="https://multi.example.com/"))
        await session.commit()

    async with async_session() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(Stream)
            .where(Stream.url == "https://multi.example.com/")
        )
        assert count == 2


async def test_document_stream_columns_nullable():
    """Existing document creation (without stream) still works — both columns nullable."""
    async with async_session() as session:
        source_id = await _make_source(session, "url")
        doc = await _make_document(session, source_id)
        await session.commit()
        assert doc.stream_id is None
        assert doc.external_id is None


async def test_document_dedup_index():
    """Two documents with the same (stream_id, external_id) violate the partial unique index."""
    stream_id = uuid.uuid4()
    async with async_session() as session:
        stream = Stream(id=stream_id, kind=StreamKind.rss, url="https://dedup.example.com/feed")
        session.add(stream)
        await session.flush()
        source_id = await _make_source(session, "rss")
        await _make_document(session, source_id, stream_id=stream_id, external_id="entry-1")
        await session.commit()

    with pytest.raises(IntegrityError):
        async with async_session() as session:
            source_id = await _make_source(session, "rss")
            await _make_document(session, source_id, stream_id=stream_id, external_id="entry-1")
            await session.commit()


async def test_document_dedup_allows_null_stream_id():
    """Two manually ingested docs (stream_id=None) don't conflict.

    The partial unique index only applies when stream_id IS NOT NULL.
    """
    async with async_session() as session:
        source_id = await _make_source(session, "file")
        await _make_document(session, source_id, stream_id=None, external_id=None)
        await _make_document(session, source_id, stream_id=None, external_id=None)
        await session.commit()

    async with async_session() as session:
        count = await session.scalar(
            select(func.count()).select_from(Document).where(Document.stream_id.is_(None))
        )
        assert count >= 2


async def test_stream_delete_nullifies_document_stream_id():
    """ON DELETE SET NULL: deleting a stream leaves its documents unlinked (stream_id→NULL)."""
    stream_id = uuid.uuid4()
    doc_id = None
    async with async_session() as session:
        stream = Stream(id=stream_id, kind=StreamKind.rss, url="https://del.example.com/feed")
        session.add(stream)
        await session.flush()
        source_id = await _make_source(session, "rss")
        doc = await _make_document(
            session, source_id, stream_id=stream_id, external_id="entry-del"
        )
        doc_id = doc.id
        await session.commit()

    async with async_session() as session:
        stream = await session.get(Stream, stream_id)
        await session.delete(stream)
        await session.commit()

    async with async_session() as session:
        doc = await session.get(Document, doc_id)
        assert doc is not None
        assert doc.stream_id is None
