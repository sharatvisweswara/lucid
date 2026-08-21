"""Focused tests for document service inbox transitions."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from hermione.db import async_session
from hermione.docs.service import (
    InboxTransitionError,
    SnoozeChangedError,
    cancel_inbox_snooze,
    query_library,
    release_due_snoozes,
    snooze_inbox_document,
    transition_inbox_documents,
)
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


async def test_snooze_compare_and_set_cancel_and_due_release():
    async with async_session() as session:
        source = Source(name="rss")
        stream = Stream(
            kind=StreamKind.rss,
            mode=StreamMode.inbox,
            url="https://snooze.example.test/feed",
        )
        session.add_all([source, stream])
        await session.commit()
        await session.refresh(source)
        await session.refresh(stream)

    document = await _inbox_document(stream=stream, source=source, title="Snooze me")
    now = datetime(2026, 8, 20, 12, tzinfo=UTC)
    first_until = now + timedelta(hours=1)
    second_until = now + timedelta(hours=2)

    assert (
        await snooze_inbox_document(document.id, until=first_until, expected_until=None, now=now)
        == first_until
    )
    assert (
        await snooze_inbox_document(
            document.id, until=second_until, expected_until=first_until, now=now
        )
        == second_until
    )
    with pytest.raises(SnoozeChangedError):
        await cancel_inbox_snooze(document.id, expected_until=first_until, now=now)

    assert await release_due_snoozes(second_until) == 1
    assert await release_due_snoozes(second_until) == 0
    async with async_session() as session:
        updated = await session.get(Document, document.id)
        assert updated is not None
        assert updated.snoozed_until is None
        assert updated.resurfaced_at == second_until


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
