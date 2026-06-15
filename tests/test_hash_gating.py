"""Tests for content-hash gating and metadata-only updates (Stage 2)."""

from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from hermione.db import async_session
from hermione.ingest.acquire import AcquiredContent
from hermione.ingest.service import compute_content_hash, update_document_source_meta
from hermione.llm import SummaryResult
from hermione.models.knowledge import (
    Chunk,
    Document,
    DocumentStatus,
    StreamKind,
    StreamTriageLedger,
    TriageDisposition,
)
from hermione.streams.service import create_stream, upsert_stream_item
from hermione.triage.service import write_ledger_entry


def _fake_embeddings(texts: list[str]) -> list[list[float]]:
    return [[0.1] * 768 for _ in texts]


@pytest.fixture(autouse=True)
def _mock_ai_services():
    with (
        patch(
            "hermione.ingest.service.summarize",
            new_callable=AsyncMock,
            return_value=SummaryResult(summary="Test summary.", abstract=None),
        ),
        patch(
            "hermione.ingest.service.embed_texts",
            new_callable=AsyncMock,
            side_effect=_fake_embeddings,
        ),
        patch(
            "hermione.ingest.service.derive_title",
            new_callable=AsyncMock,
            return_value="Doc",
        ),
        patch(
            "hermione.ingest.service.extract_entities",
            new_callable=AsyncMock,
            return_value=[],
        ),
    ):
        yield


# ---------------------------------------------------------------------------
# compute_content_hash
# ---------------------------------------------------------------------------


def test_compute_content_hash_deterministic():
    """Same inputs must produce the same hash."""
    h1 = compute_content_hash(title="PR #42", body="Fix bug", state="open")
    h2 = compute_content_hash(title="PR #42", body="Fix bug", state="open")
    assert h1 == h2
    assert len(h1) == 64  # sha256 hex


def test_compute_content_hash_sensitive_to_fields():
    """Changing any field must change the hash."""
    base = compute_content_hash(title="PR #42", body="Fix bug", state="open")
    assert compute_content_hash(title="PR #43", body="Fix bug", state="open") != base
    assert compute_content_hash(title="PR #42", body="Fix bugs", state="open") != base
    assert compute_content_hash(title="PR #42", body="Fix bug", state="closed") != base


def test_compute_content_hash_ignores_extra_whitespace():
    """Leading/trailing whitespace on individual fields should not matter if the
    concatenated result is the same."""
    h1 = compute_content_hash(title="  PR #42  ", body="Fix bug", state="open")
    h2 = compute_content_hash(title="PR #42", body="Fix bug", state="open")
    assert h1 == h2


# ---------------------------------------------------------------------------
# update_document_source_meta
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_document_source_meta_changes_meta_only():
    """A metadata-only update must change source_meta but leave chunks/summary intact."""
    stream = await create_stream(kind=StreamKind.rss, url="https://meta.example.com")
    external_id = "meta-item-001"

    acquired_v1 = AcquiredContent(
        raw_bytes=b"content v1",
        content_type="text/plain",
        title="Doc",
        meta={"labels": ["bug"], "state": "open"},
    )
    doc_id = await upsert_stream_item(acquired_v1, "test-source", stream.id, external_id)

    # record chunks before
    async with async_session() as session:
        chunks_before = (
            (await session.execute(select(Chunk).where(Chunk.document_id == doc_id)))
            .scalars()
            .all()
        )
        doc_before = await session.get(Document, doc_id)
        nc_before = doc_before.normalized_content

    # metadata-only update
    await update_document_source_meta(
        document_id=doc_id,
        source_meta={"labels": ["bug", "enhancement"], "state": "open"},
    )

    async with async_session() as session:
        doc_after = await session.get(Document, doc_id)
        chunks_after = (
            (await session.execute(select(Chunk).where(Chunk.document_id == doc_id)))
            .scalars()
            .all()
        )

        assert doc_after.source_meta == {"labels": ["bug", "enhancement"], "state": "open"}
        assert doc_after.status == DocumentStatus.ready  # unchanged
        # chunks and normalized content untouched
        assert len(chunks_after) == len(chunks_before)
        assert doc_after.normalized_content == nc_before


@pytest.mark.asyncio
async def test_update_document_source_meta_bumps_updated_at():
    """Metadata-only update should bump updated_at so the document surfaces as changed."""
    stream = await create_stream(kind=StreamKind.rss, url="https://meta2.example.com")
    external_id = "meta-item-002"

    doc_id = await upsert_stream_item(
        AcquiredContent(
            raw_bytes=b"hello",
            content_type="text/plain",
            title="Doc",
            meta={"state": "open"},
        ),
        "test-source",
        stream.id,
        external_id,
    )

    async with async_session() as session:
        doc_before = await session.get(Document, doc_id)
        updated_before = doc_before.updated_at

    import asyncio

    await asyncio.sleep(0.05)

    await update_document_source_meta(doc_id, {"state": "closed"})

    async with async_session() as session:
        doc_after = await session.get(Document, doc_id)
        assert doc_after.updated_at > updated_before


# ---------------------------------------------------------------------------
# Ledger-driven hash gating (integration)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_hash_gate_metadata_only_when_hash_unchanged():
    """When source_version changes but content_hash stays the same, only
    source_meta is updated and the ledger records the new source_version
    without triggering full reprocessing."""
    stream = await create_stream(kind=StreamKind.rss, url="https://hash.example.com")
    external_id = "hash-item-001"

    # initial ingestion
    acquired = AcquiredContent(
        raw_bytes=b"hello world",
        content_type="text/plain",
        title="Doc",
        meta={"state": "open"},
    )
    doc_id = await upsert_stream_item(acquired, "test-source", stream.id, external_id)

    content_hash = compute_content_hash(title="Doc", body="hello world", state="open")
    await write_ledger_entry(
        stream_id=stream.id,
        external_id=external_id,
        disposition=TriageDisposition.indexed,
        decided_by_rule="new",
        policy_version="1.0",
        source_version="v1",
        content_hash=content_hash,
        document_id=doc_id,
    )

    # record state before
    async with async_session() as session:
        chunks_before = len(
            (await session.execute(select(Chunk).where(Chunk.document_id == doc_id)))
            .scalars()
            .all()
        )
        doc_before = await session.get(Document, doc_id)
        nc_before = doc_before.normalized_content

    # simulate a cosmetic change: version moved but hash same
    await update_document_source_meta(doc_id, {"state": "open", "labels": ["prio"]})

    # update ledger
    await write_ledger_entry(
        stream_id=stream.id,
        external_id=external_id,
        disposition=TriageDisposition.indexed,
        decided_by_rule="metadata_update",
        policy_version="1.0",
        source_version="v2",
        content_hash=content_hash,  # SAME hash
        document_id=doc_id,
    )

    async with async_session() as session:
        chunks_after = len(
            (await session.execute(select(Chunk).where(Chunk.document_id == doc_id)))
            .scalars()
            .all()
        )
        doc_after = await session.get(Document, doc_id)
        assert doc_after.source_meta == {"state": "open", "labels": ["prio"]}
        assert chunks_after == chunks_before
        assert doc_after.normalized_content == nc_before

        ledger = (
            await session.execute(
                select(StreamTriageLedger).where(
                    StreamTriageLedger.stream_id == stream.id,
                    StreamTriageLedger.external_id == external_id,
                )
            )
        ).scalar_one()
        assert ledger.source_version == "v2"
        assert ledger.content_hash == content_hash
