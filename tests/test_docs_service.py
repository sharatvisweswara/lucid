"""Focused tests for document service inbox transitions."""

import uuid

import pytest

from hermione.db import async_session
from hermione.docs.service import InboxTransitionError, query_library, transition_inbox_documents
from hermione.graph.service import merge_entities
from hermione.models.knowledge import (
    Document,
    DocumentEntity,
    DocumentStatus,
    Entity,
    Source,
    Stream,
    StreamKind,
    StreamMode,
)


async def _inbox_document(*, stream: Stream, source: Source, title: str) -> Document:
    document = Document(
        title=title,
        content_type="text/plain",
        source_id=source.id,
        status=DocumentStatus.ready,
        stream_id=stream.id,
        external_id=str(uuid.uuid4()),
    )
    async with async_session() as session:
        session.add(document)
        await session.commit()
        await session.refresh(document)
    return document


async def test_transition_inbox_documents_rejects_ineligible_batch_without_changes():
    async with async_session() as session:
        source = Source(name="rss")
        inbox = Stream(
            kind=StreamKind.rss,
            mode=StreamMode.inbox,
            url="https://inbox.example.test/feed",
        )
        capture = Stream(
            kind=StreamKind.rss,
            mode=StreamMode.capture,
            url="https://capture.example.test/feed",
        )
        session.add_all([source, inbox, capture])
        await session.commit()
        await session.refresh(source)
        await session.refresh(inbox)
        await session.refresh(capture)

    active = await _inbox_document(stream=inbox, source=source, title="Active")
    ineligible = await _inbox_document(stream=capture, source=source, title="Capture")

    with pytest.raises(InboxTransitionError):
        await transition_inbox_documents([active.id, ineligible.id], archived=True)

    async with async_session() as session:
        assert (await session.get(Document, active.id)).archived_at is None


async def test_query_library_resolves_retired_entity_id():
    async with async_session() as session:
        source = Source(name="note")
        session.add(source)
        await session.flush()
        document = Document(
            title="Merged entity document",
            content_type="text/plain",
            source_id=source.id,
            status=DocumentStatus.ready,
        )
        retired = Entity(name="Old library entity", entity_type="organization")
        canonical = Entity(name="Canonical library entity", entity_type="organization")
        session.add_all([document, retired, canonical])
        await session.flush()
        session.add(DocumentEntity(document_id=document.id, entity_id=retired.id, mention_count=1))
        document_id = document.id
        retired_id, canonical_id = retired.id, canonical.id
        await session.commit()

    await merge_entities(retired_id, canonical_id)
    rows = await query_library(entity=retired_id)

    assert [row.document_id for row in rows] == [document_id]
