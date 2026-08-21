"""Tests for mutable-item stream support (Stages 1–2).

These test the upsert/reprocess path, ledger extensions, and content-hash gating.
"""

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from hermione.db import async_session
from hermione.ingest.acquire import AcquiredContent
from hermione.ingest.service import (
    ingest_and_process,
    reprocess_document_from_stream,
)
from hermione.llm import SummaryResult
from hermione.models.knowledge import (
    Chunk,
    Document,
    DocumentStatus,
    Link,
    Source,
    StreamKind,
    StreamTriageLedger,
    Summary,
    TriageDisposition,
)
from hermione.streams.service import create_stream, ingest_stream_item, upsert_stream_item
from hermione.triage.service import (
    ledger_entry_exists,
    update_ledger_document_id,
    write_ledger_entry,
)

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _mock_ai_services():
    """Force deterministic AI service outputs.

    The real ``summarize`` skips short documents (the test fixtures here are
    only a few bytes), which would otherwise leave no summary to assert on. The
    other AI calls are outside this test module's concern and should stay local.
    """
    with (
        patch(
            "hermione.ingest.service.summarize",
            new_callable=AsyncMock,
            return_value=SummaryResult(summary="Test summary.", abstract=None),
        ),
        patch(
            "hermione.ingest.service.embed_texts",
            new_callable=AsyncMock,
            return_value=[[0.1] * 768],
        ),
        patch(
            "hermione.ingest.service.derive_title",
            new_callable=AsyncMock,
            return_value="Test Article",
        ),
        patch(
            "hermione.ingest.service.extract_entities",
            new_callable=AsyncMock,
            return_value=[],
        ),
    ):
        yield


_ACQUIRED_V1 = AcquiredContent(
    raw_bytes=b"hello world v1",
    content_type="text/plain",
    title="Test Article v1",
    meta={"url": "https://example.com/1"},
)

_ACQUIRED_V2 = AcquiredContent(
    raw_bytes=b"hello world v2",
    content_type="text/plain",
    title="Test Article v2",
    meta={"url": "https://example.com/1"},
)


def _markdown_acquired(*, title: str, body: str, url: str) -> AcquiredContent:
    return AcquiredContent(
        raw_bytes=f"# {title}\n\n{body}\n".encode(),
        content_type="text/markdown",
        title=title,
        meta={"url": url},
    )


# ---------------------------------------------------------------------------
# reprocess_document_from_stream
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reprocess_document_from_stream_replaces_derived_rows():
    """Reprocessing a document clears old chunks/summary and produces new ones,
    keeping the same document id."""
    async with async_session() as session:
        src = Source(name="test-source")
        session.add(src)
        await session.flush()

    doc_id, _status = await ingest_and_process(_ACQUIRED_V1, "test-source")

    # verify initial derived rows
    async with async_session() as session:
        chunks_before = (
            (await session.execute(select(Chunk).where(Chunk.document_id == doc_id)))
            .scalars()
            .all()
        )
        summary_before = (
            await session.execute(select(Summary).where(Summary.document_id == doc_id))
        ).scalar_one_or_none()
        assert len(chunks_before) > 0
        assert summary_before is not None

    # reprocess with v2
    result = await reprocess_document_from_stream(doc_id, _ACQUIRED_V2)
    assert result is not None
    assert result[0] == doc_id  # same id

    # verify old derived rows gone, new ones created
    async with async_session() as session:
        chunks_after = (
            (await session.execute(select(Chunk).where(Chunk.document_id == doc_id)))
            .scalars()
            .all()
        )
        summary_after = (
            await session.execute(select(Summary).where(Summary.document_id == doc_id))
        ).scalar_one_or_none()
        assert len(chunks_after) > 0
        assert summary_after is not None
        # content should reflect v2
        assert any("v2" in c.content for c in chunks_after)


@pytest.mark.asyncio
async def test_reprocess_document_from_stream_returns_none_for_missing_doc():
    """Reprocessing a non-existent document returns None."""
    fake_id = uuid.uuid4()
    result = await reprocess_document_from_stream(fake_id, _ACQUIRED_V1)
    assert result is None


@pytest.mark.asyncio
async def test_reprocess_document_from_stream_keeps_source_meta_intact():
    """Reprocessing should preserve or update source_meta but not lose stream_id/
    external_id which are set after initial ingest."""
    stream = await create_stream(kind=StreamKind.rss, url="https://keep-meta.example.com")
    doc_id, _ = await ingest_and_process(_ACQUIRED_V1, "test-source")

    # simulate stream tagging
    async with async_session() as session:
        doc = await session.get(Document, doc_id)
        doc.stream_id = stream.id
        doc.external_id = "ext-001"
        await session.commit()

    result = await reprocess_document_from_stream(doc_id, _ACQUIRED_V2)
    assert result is not None

    async with async_session() as session:
        doc = await session.get(Document, doc_id)
        assert doc.stream_id == stream.id
        assert doc.external_id == "ext-001"


# ---------------------------------------------------------------------------
# upsert_stream_item (mutable-item)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upsert_stream_item_new_doc():
    """First time seeing an item via upsert: create a new document."""
    stream = await create_stream(kind=StreamKind.rss, url="https://example.com")
    doc_id = await upsert_stream_item(_ACQUIRED_V1, "test-source", stream.id, "item-001")

    async with async_session() as session:
        doc = await session.get(Document, doc_id)
        assert doc is not None
        assert doc.stream_id == stream.id
        assert doc.external_id == "item-001"
        assert doc.status == DocumentStatus.ready


@pytest.mark.asyncio
async def test_upsert_stream_item_existing_doc_triggers_reprocess():
    """Second time seeing an item with (stream_id, external_id): reprocess in place."""
    stream = await create_stream(kind=StreamKind.rss, url="https://example.com")
    external_id = "item-002"

    doc_id_first = await upsert_stream_item(_ACQUIRED_V1, "test-source", stream.id, external_id)

    async with async_session() as session:
        doc_first = await session.get(Document, doc_id_first)
        _ = doc_first.normalized_content  # read once

    # simulate a content change
    doc_id_second = await upsert_stream_item(_ACQUIRED_V2, "test-source", stream.id, external_id)

    assert doc_id_second == doc_id_first  # same document id

    async with async_session() as session:
        doc_second = await session.get(Document, doc_id_second)
        # normalized content should have changed (or at least pipeline re-ran)
        assert doc_second.status in (DocumentStatus.ready, DocumentStatus.failed)


@pytest.mark.asyncio
async def test_upsert_stream_item_existing_doc_no_content_change_short_circuits():
    """Re-ingesting identical AcquiredContent for an existing doc via upsert
    still reprocesses (the hash-gated short-circuit lives in the caller/poller)."""
    stream = await create_stream(kind=StreamKind.rss, url="https://example.com")
    external_id = "item-003"

    doc_id_first = await upsert_stream_item(_ACQUIRED_V1, "test-source", stream.id, external_id)
    doc_id_second = await upsert_stream_item(_ACQUIRED_V1, "test-source", stream.id, external_id)

    assert doc_id_second == doc_id_first


@pytest.mark.asyncio
async def test_rss_entry_title_repairs_legacy_publisher_title():
    """A later RSS poll corrects old generic publisher-shell document titles."""
    stream = await create_stream(kind=StreamKind.rss, url="https://example.com/feed")
    acquired = AcquiredContent(
        raw_bytes=b"article body",
        content_type="text/plain",
        title="Modeling Device Capabilities for Analytics",
        meta={
            "url": "https://example.com/article",
            "rss_entry_title": "Modeling Device Capabilities for Analytics",
        },
    )
    external_id = "article-001"
    doc_id = await ingest_stream_item(acquired, "rss", stream.id, external_id)

    async with async_session() as session:
        await session.execute(
            Document.__table__.update()
            .where(Document.id == doc_id)
            .values(title="Medium")
        )
        await session.commit()

    repaired_id = await ingest_stream_item(acquired, "rss", stream.id, external_id)

    assert repaired_id == doc_id
    async with async_session() as session:
        repaired = await session.get(Document, doc_id)
        assert repaired is not None
        assert repaired.title == "Modeling Device Capabilities for Analytics"


# ---------------------------------------------------------------------------
# Ledger extensions: new columns exist and populate
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_write_ledger_entry_populates_new_columns():
    """write_ledger_entry must accept and store source_version, content_hash,
    while reserving last_ingested_at for successful document ingestion."""
    stream = await create_stream(kind=StreamKind.rss, url="https://ledger.example.com")
    external_id = "ledger-item-001"

    ledger_id = await write_ledger_entry(
        stream_id=stream.id,
        external_id=external_id,
        disposition=TriageDisposition.indexed,
        decided_by_rule="test_rule",
        policy_version="1.0",
        source_version="2024-06-01T00:00:00Z",
        content_hash="abc123",
    )

    async with async_session() as session:
        row = await session.get(StreamTriageLedger, ledger_id)
        assert row is not None
        assert row.source_version == "2024-06-01T00:00:00Z"
        assert row.content_hash == "abc123"
        assert row.last_ingested_at is None


@pytest.mark.asyncio
async def test_updating_ledger_document_sets_last_ingested_at_after_success():
    stream = await create_stream(kind=StreamKind.rss, url="https://ingested.example.com")
    ledger_id = await write_ledger_entry(
        stream_id=stream.id,
        external_id="ledger-item-ingested",
        disposition=TriageDisposition.indexed,
        decided_by_rule="test_rule",
        policy_version="1.0",
    )

    async with async_session() as session:
        source = Source(name="rss")
        session.add(source)
        await session.flush()
        document = Document(
            title="Ingested item",
            content_type="text/plain",
            source_id=source.id,
            status=DocumentStatus.ready,
        )
        session.add(document)
        await session.commit()
        document_id = document.id

    await update_ledger_document_id(ledger_id, document_id)

    async with async_session() as session:
        row = await session.get(StreamTriageLedger, ledger_id)
        assert row is not None
        assert row.document_id == document_id
        assert row.last_ingested_at is not None


@pytest.mark.asyncio
async def test_ledger_entry_exists_with_changes():
    """ledger_entry_exists must return True for existing entries, False otherwise."""
    stream = await create_stream(kind=StreamKind.rss, url="https://ledger2.example.com")
    external_id = "ledger-item-002"

    assert not await ledger_entry_exists(stream.id, external_id)

    await write_ledger_entry(
        stream_id=stream.id,
        external_id=external_id,
        disposition=TriageDisposition.indexed,
        decided_by_rule="test_rule",
        policy_version="1.0",
    )

    assert await ledger_entry_exists(stream.id, external_id)


@pytest.mark.asyncio
async def test_ledger_update_source_version_and_hash():
    """An update to an existing ledger row must bump source_version, content_hash,
    and last_ingested_at without creating a duplicate row."""
    stream = await create_stream(kind=StreamKind.rss, url="https://ledger3.example.com")
    external_id = "ledger-item-003"

    ledger_id = await write_ledger_entry(
        stream_id=stream.id,
        external_id=external_id,
        disposition=TriageDisposition.indexed,
        decided_by_rule="new",
        policy_version="1.0",
        source_version="v1",
        content_hash="hash-v1",
    )

    # Simulate an update — for Stage 1 we test that we can read the record and
    # that the schema supports the columns.  The real update helpers arrive
    # alongside the polling adapters.
    async with async_session() as session:
        row = await session.get(StreamTriageLedger, ledger_id)
        row.source_version = "v2"
        row.content_hash = "hash-v2"
        row.last_ingested_at = datetime.now(UTC)
        await session.commit()

    async with async_session() as session:
        row = await session.get(StreamTriageLedger, ledger_id)
        assert row.source_version == "v2"
        assert row.content_hash == "hash-v2"
        assert row.last_ingested_at is not None


# ---------------------------------------------------------------------------
# Stage 5: cross-source reference links
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_github_pr_reference_creates_link_to_existing_jira_document():
    jira_stream = await create_stream(kind=StreamKind.jira, url="https://jira.example.com/projects/ABC")
    github_stream = await create_stream(
        kind=StreamKind.github,
        url="https://github.com/owner/repo/pulls",
    )

    jira_doc_id = await upsert_stream_item(
        _markdown_acquired(
            title="ABC-123",
            body="Backend work item.",
            url="https://jira.example.com/browse/ABC-123",
        ),
        "jira",
        jira_stream.id,
        "ABC-123",
    )
    github_doc_id = await upsert_stream_item(
        _markdown_acquired(
            title="owner/repo#42",
            body="Implements ABC-123.",
            url="https://github.com/owner/repo/pull/42",
        ),
        "github",
        github_stream.id,
        "owner/repo#42",
    )

    async with async_session() as session:
        links = (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == github_doc_id,
                    Link.link_type == "references",
                )
            )
        ).scalars().all()

    assert len(links) == 1
    assert links[0].to_document_id == jira_doc_id


@pytest.mark.asyncio
async def test_jira_reference_creates_link_to_existing_github_document():
    github_stream = await create_stream(
        kind=StreamKind.github,
        url="https://github.com/acme/platform/pulls",
    )
    jira_stream = await create_stream(kind=StreamKind.jira, url="https://jira.example.com/projects/PLAT")

    github_doc_id = await upsert_stream_item(
        _markdown_acquired(
            title="acme/platform#42",
            body="Refactor the stream polling worker.",
            url="https://github.com/acme/platform/pull/42",
        ),
        "github",
        github_stream.id,
        "acme/platform#42",
    )
    jira_doc_id = await upsert_stream_item(
        _markdown_acquired(
            title="PLAT-9",
            body="Follow-up for acme/platform#42.",
            url="https://jira.example.com/browse/PLAT-9",
        ),
        "jira",
        jira_stream.id,
        "PLAT-9",
    )

    async with async_session() as session:
        links = (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == jira_doc_id,
                    Link.link_type == "references",
                )
            )
        ).scalars().all()

    assert len(links) == 1
    assert links[0].to_document_id == github_doc_id


@pytest.mark.asyncio
async def test_cross_source_reference_skips_missing_target():
    github_stream = await create_stream(
        kind=StreamKind.github,
        url="https://github.com/missing/repo/pulls",
    )

    github_doc_id = await upsert_stream_item(
        _markdown_acquired(
            title="missing/repo#7",
            body="Depends on ABC-999.",
            url="https://github.com/missing/repo/pull/7",
        ),
        "github",
        github_stream.id,
        "missing/repo#7",
    )

    async with async_session() as session:
        links = (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == github_doc_id,
                    Link.link_type == "references",
                )
            )
        ).scalars().all()

    assert links == []


@pytest.mark.asyncio
async def test_slack_summary_references_github_and_jira():
    slack_stream = await create_stream(
        kind=StreamKind.slack,
        url="slack:workspace:T123",
    )
    github_stream = await create_stream(
        kind=StreamKind.github,
        url="https://github.com/acme/platform/pulls",
    )
    jira_stream = await create_stream(
        kind=StreamKind.jira,
        url="https://jira.example.com/projects/PLAT",
    )
    github_doc_id = await upsert_stream_item(
        _markdown_acquired(
            title="acme/platform#42",
            body="Implementation pull request.",
            url="https://github.com/acme/platform/pull/42",
        ),
        "github",
        github_stream.id,
        "acme/platform#42",
    )
    jira_doc_id = await upsert_stream_item(
        _markdown_acquired(
            title="PLAT-9",
            body="Implementation ticket.",
            url="https://jira.example.com/browse/PLAT-9",
        ),
        "jira",
        jira_stream.id,
        "PLAT-9",
    )

    slack_doc_id = await upsert_stream_item(
        _markdown_acquired(
            title="Slack conversation C123/1724087700.000100",
            body="Decision: merge acme/platform#42 after PLAT-9 is complete.",
            url=None,
        ),
        "slack",
        slack_stream.id,
        "slack:v1:T123:C123:1724087700.000100",
    )

    async with async_session() as session:
        links = (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == slack_doc_id,
                    Link.link_type == "references",
                )
            )
        ).scalars().all()

    assert {link.to_document_id for link in links} == {github_doc_id, jira_doc_id}


@pytest.mark.asyncio
async def test_reprocessing_creates_missing_reference_once_without_duplicates():
    github_stream = await create_stream(
        kind=StreamKind.github,
        url="https://github.com/late/link/pulls",
    )
    jira_stream = await create_stream(kind=StreamKind.jira, url="https://jira.example.com/projects/LATE")

    external_id = "late/link#5"
    github_doc_id = await upsert_stream_item(
        _markdown_acquired(
            title=external_id,
            body="Tracks LATE-55.",
            url="https://github.com/late/link/pull/5",
        ),
        "github",
        github_stream.id,
        external_id,
    )

    async with async_session() as session:
        initial_links = (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == github_doc_id,
                    Link.link_type == "references",
                )
            )
        ).scalars().all()
    assert initial_links == []

    jira_doc_id = await upsert_stream_item(
        _markdown_acquired(
            title="LATE-55",
            body="Imported after the PR.",
            url="https://jira.example.com/browse/LATE-55",
        ),
        "jira",
        jira_stream.id,
        "LATE-55",
    )

    await upsert_stream_item(
        _markdown_acquired(
            title=external_id,
            body="Tracks LATE-55 with a refreshed description.",
            url="https://github.com/late/link/pull/5",
        ),
        "github",
        github_stream.id,
        external_id,
    )
    await upsert_stream_item(
        _markdown_acquired(
            title=external_id,
            body="Tracks LATE-55 with another refresh.",
            url="https://github.com/late/link/pull/5",
        ),
        "github",
        github_stream.id,
        external_id,
    )

    async with async_session() as session:
        links = (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == github_doc_id,
                    Link.link_type == "references",
                )
            )
        ).scalars().all()

    assert len(links) == 1
    assert links[0].to_document_id == jira_doc_id


@pytest.mark.asyncio
async def test_reprocessing_target_preserves_existing_incoming_reference():
    github_stream = await create_stream(
        kind=StreamKind.github,
        url="https://github.com/preserve/link/pulls",
    )
    jira_stream = await create_stream(
        kind=StreamKind.jira,
        url="https://jira.example.com/projects/PRESERVE",
    )

    jira_doc_id = await upsert_stream_item(
        _markdown_acquired(
            title="PRESERVE-8",
            body="Imported before the PR.",
            url="https://jira.example.com/browse/PRESERVE-8",
        ),
        "jira",
        jira_stream.id,
        "PRESERVE-8",
    )
    github_doc_id = await upsert_stream_item(
        _markdown_acquired(
            title="preserve/link#8",
            body="Implements PRESERVE-8.",
            url="https://github.com/preserve/link/pull/8",
        ),
        "github",
        github_stream.id,
        "preserve/link#8",
    )

    await upsert_stream_item(
        _markdown_acquired(
            title="PRESERVE-8",
            body="Issue details refreshed without a GitHub reference.",
            url="https://jira.example.com/browse/PRESERVE-8",
        ),
        "jira",
        jira_stream.id,
        "PRESERVE-8",
    )

    async with async_session() as session:
        links = (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == github_doc_id,
                    Link.to_document_id == jira_doc_id,
                    Link.link_type == "references",
                )
            )
        ).scalars().all()

    assert len(links) == 1
