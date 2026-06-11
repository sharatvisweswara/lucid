"""Pipeline integration tests — mock AI services, hit real DB."""

from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from hermione.db import async_session
from hermione.ingest.acquire import acquire_note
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
    ):
        mock_embed.side_effect = _fake_embeddings
        mock_summarize.side_effect = _fake_summary
        yield mock_embed, mock_summarize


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
