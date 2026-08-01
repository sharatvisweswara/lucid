"""Pipeline integration tests — mock AI services, hit real DB."""

from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from hermione.db import async_session
from hermione.ingest.acquire import AcquiredContent, acquire_note
from hermione.ingest.normalize import NormalizedDocument
from hermione.ingest.service import ingest_and_process
from hermione.llm import SummaryResult
from hermione.models.knowledge import Chunk, Document, DocumentStatus, Summary


def _fake_embeddings(texts: list[str]) -> list[list[float]]:
    return [[0.1] * 768 for _ in texts]


def _fake_summary(*_args, **_kwargs) -> SummaryResult:
    return SummaryResult(summary="Test summary.", abstract="Test summary.\n\n- Point 1")


@pytest.fixture
def _mock_ai():
    with (
        patch("hermione.ingest.service.embed_texts", new_callable=AsyncMock) as mock_embed,
        patch("hermione.ingest.service.summarize", new_callable=AsyncMock) as mock_summarize,
        patch("hermione.ingest.service.extract_entities", new_callable=AsyncMock) as mock_entities,
    ):
        mock_embed.side_effect = _fake_embeddings
        mock_summarize.side_effect = _fake_summary
        mock_entities.return_value = []
        yield mock_embed, mock_summarize, mock_entities


@pytest.mark.usefixtures("_mock_ai")
async def test_ingest_note_pipeline():
    note_text = "This is a test note about knowledge engines."
    acquired = acquire_note(note_text)
    doc_id, _ = await ingest_and_process(acquired, source_name="note", note_text=note_text)

    async with async_session() as session:
        doc = await session.get(Document, doc_id)
        assert doc is not None
        assert doc.status == DocumentStatus.ready
        assert doc.normalized_content is not None
        assert doc.error_message is None

        chunks = (
            (await session.execute(select(Chunk).where(Chunk.document_id == doc_id)))
            .scalars()
            .all()
        )
        assert len(chunks) >= 1
        assert chunks[0].embedding is not None
        # metadata columns exist (None for notes which use chunk_text fallback)
        assert chunks[0].section_path is None
        assert chunks[0].chunk_type is None

        summary = (
            await session.execute(select(Summary).where(Summary.document_id == doc_id))
        ).scalar_one()
        assert summary.summary == "Test summary."


@pytest.mark.usefixtures("_mock_ai")
async def test_ingest_empty_note_fails_gracefully():
    acquired = acquire_note("")
    doc_id, _ = await ingest_and_process(acquired, source_name="note", note_text="")

    async with async_session() as session:
        doc = await session.get(Document, doc_id)
        assert doc.status == DocumentStatus.failed
        assert doc.error_message is not None


async def test_ingest_with_broken_embedding():
    with (
        patch(
            "hermione.ingest.service.embed_texts",
            new_callable=AsyncMock,
            side_effect=ConnectionError("Ollama not running"),
        ),
        patch("hermione.ingest.service.summarize", new_callable=AsyncMock),
    ):
        acquired = acquire_note("test note")
        doc_id, _ = await ingest_and_process(acquired, source_name="note", note_text="test note")

    async with async_session() as session:
        doc = await session.get(Document, doc_id)
        assert doc.status == DocumentStatus.failed
        assert "Ollama not running" in doc.error_message


async def test_email_pipeline_cleans_markdown_before_chunking():
    acquired = AcquiredContent(
        raw_bytes=b"<html><body><p>Noisy email</p></body></html>",
        content_type="text/html",
        title="Noisy Email",
        meta={"email_body_source": "html"},
    )
    cleaned = "# Noisy Email\n\nClean body only.\n\nTrack package\n\nKeep Shopping\n\n$12.99"
    final_cleaned = "# Noisy Email\n\nClean body only."

    with (
        patch(
            "hermione.ingest.service.normalize_email_html",
            return_value=NormalizedDocument(
                markdown="# Noisy Email\n\nClean body.\n\nCONFIDENTIALITY NOTICE",
                canonical_json=None,
            ),
        ),
        patch(
            "hermione.ingest.service.clean_email_markdown",
            new_callable=AsyncMock,
            return_value=cleaned,
        ) as mock_clean,
        patch("hermione.ingest.service.embed_texts", new_callable=AsyncMock) as mock_embed,
        patch("hermione.ingest.service.summarize", new_callable=AsyncMock) as mock_summarize,
        patch("hermione.ingest.service.derive_title", new_callable=AsyncMock) as mock_title,
        patch("hermione.ingest.service.extract_entities", new_callable=AsyncMock) as mock_entities,
    ):
        mock_embed.side_effect = _fake_embeddings
        mock_summarize.side_effect = _fake_summary
        mock_title.return_value = "Noisy Email"
        mock_entities.return_value = []

        doc_id, status = await ingest_and_process(acquired, source_name="email")

    assert status == DocumentStatus.ready
    mock_clean.assert_awaited_once()
    assert mock_clean.call_args.args[0] == "# Noisy Email\n\nClean body."
    assert mock_embed.call_args.args[0] == [final_cleaned]
    assert mock_summarize.call_args.args[0] == final_cleaned
    assert mock_summarize.call_args.kwargs["force"] is True

    async with async_session() as session:
        doc = await session.get(Document, doc_id)
        assert doc.normalized_content == final_cleaned


async def test_non_email_pipeline_does_not_clean_markdown():
    acquired = AcquiredContent(
        raw_bytes=b"# Feed Item\n\nBody",
        content_type="text/markdown",
        title="Feed Item",
        meta={},
    )

    with (
        patch(
            "hermione.ingest.service.normalize",
            return_value=NormalizedDocument(markdown="# Feed Item\n\nBody", canonical_json=None),
        ),
        patch(
            "hermione.ingest.service.clean_email_markdown", new_callable=AsyncMock
        ) as mock_clean,
        patch("hermione.ingest.service.embed_texts", new_callable=AsyncMock) as mock_embed,
        patch("hermione.ingest.service.summarize", new_callable=AsyncMock) as mock_summarize,
        patch("hermione.ingest.service.derive_title", new_callable=AsyncMock) as mock_title,
        patch("hermione.ingest.service.extract_entities", new_callable=AsyncMock) as mock_entities,
    ):
        mock_embed.side_effect = _fake_embeddings
        mock_summarize.side_effect = _fake_summary
        mock_title.return_value = "Feed Item"
        mock_entities.return_value = []

        _, status = await ingest_and_process(acquired, source_name="rss")

    assert status == DocumentStatus.ready
    mock_clean.assert_not_awaited()


async def test_rss_pipeline_keeps_medium_entry_title_over_generic_page_title():
    acquired = AcquiredContent(
        raw_bytes=b"Medium article body",
        content_type="text/html",
        title="Modeling Device Capabilities for Analytics",
        meta={"rss_entry_title": "Modeling Device Capabilities for Analytics"},
    )

    with (
        patch(
            "hermione.ingest.service.normalize",
            return_value=NormalizedDocument(
                markdown="Netflix supports a diverse ecosystem of devices.",
                canonical_json=None,
                extracted_title="Medium",
            ),
        ),
        patch("hermione.ingest.service.embed_texts", new_callable=AsyncMock) as mock_embed,
        patch("hermione.ingest.service.summarize", new_callable=AsyncMock) as mock_summarize,
        patch("hermione.ingest.service.extract_entities", new_callable=AsyncMock) as mock_entities,
    ):
        mock_embed.side_effect = _fake_embeddings
        mock_summarize.side_effect = _fake_summary
        mock_entities.return_value = []

        doc_id, status = await ingest_and_process(acquired, source_name="rss")

    assert status == DocumentStatus.ready
    async with async_session() as session:
        doc = await session.get(Document, doc_id)
        assert doc is not None
        assert doc.title == "Modeling Device Capabilities for Analytics"
