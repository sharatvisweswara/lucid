from unittest.mock import AsyncMock, patch

from hermione.db import async_session
from hermione.models.knowledge import Chunk, Document, DocumentStatus, Link, Source
from hermione.query.service import search, search_chunks, search_page


async def _source(name: str = "note") -> Source:
    async with async_session() as session:
        source = Source(name=name)
        session.add(source)
        await session.commit()
        await session.refresh(source)
        return source


async def _document(
    source_id: int,
    *,
    title: str,
    content: str,
    embedding: list[float] | None,
    section_path: str | None = None,
) -> Document:
    async with async_session() as session:
        document = Document(
            title=title,
            content_type="text/plain",
            normalized_content=content,
            source_id=source_id,
            status=DocumentStatus.ready,
            source_meta={},
        )
        session.add(document)
        await session.flush()
        session.add(
            Chunk(
                document_id=document.id,
                position=0,
                content=content,
                embedding=embedding,
                section_path=section_path,
            )
        )
        await session.commit()
        await session.refresh(document)
        return document


async def test_search_does_not_expand_related_documents_by_default():
    source = await _source()
    direct = await _document(
        source.id,
        title="Hybrid retrieval design",
        content="RRF combines vector and full text search signals.",
        embedding=[1.0, 0.0, 0.0],
    )
    related = await _document(
        source.id,
        title="Calendar planning",
        content="Sprint planning notes with no retrieval terms.",
        embedding=[0.0, 1.0, 0.0],
    )

    async with async_session() as session:
        session.add(
            Link(
                from_document_id=direct.id,
                to_document_id=related.id,
                link_type="same-topic",
                score=1.0,
                evidence="shares entities",
            )
        )
        await session.commit()

    with patch("hermione.query.service.embed_query", new_callable=AsyncMock) as embed:
        embed.return_value = [1.0, 0.0, 0.0]
        results = await search("RRF full text", limit=2)
        expanded_results = await search("RRF full text", limit=2, expand=True)

    assert [r.document_id for r in results] == [direct.id]
    assert [r.document_id for r in expanded_results] == [direct.id, related.id]


async def test_search_chunks_rejects_weak_vector_only_neighbors():
    source = await _source()
    await _document(
        source.id,
        title="Unrelated note",
        content="Completely unrelated kitchen checklist.",
        embedding=[0.0, 1.0, 0.0],
    )

    with patch("hermione.query.service.embed_query", new_callable=AsyncMock) as embed:
        embed.return_value = [1.0, 0.0, 0.0]
        results = await search_chunks("hybrid retrieval", limit=5)

    assert results == []


async def test_search_matches_document_title_as_full_text_signal():
    source = await _source()
    document = await _document(
        source.id,
        title="pgvector architecture notes",
        content="This chunk describes local storage choices without the keyword.",
        embedding=[0.0, 1.0, 0.0],
        section_path="Architecture",
    )

    with patch("hermione.query.service.embed_query", new_callable=AsyncMock) as embed:
        embed.return_value = [1.0, 0.0, 0.0]
        results = await search("pgvector", limit=5)

    assert [r.document_id for r in results] == [document.id]


async def test_search_ignores_blank_queries():
    with patch("hermione.query.service.embed_query", new_callable=AsyncMock) as embed:
        results = await search("  ", limit=5)

    embed.assert_not_awaited()
    assert results == []


async def test_search_page_reports_total_count_and_offset():
    source = await _source()
    await _document(
        source.id,
        title="Hybrid retrieval design",
        content="RRF combines vector search with full text search.",
        embedding=[1.0, 0.0, 0.0],
    )
    await _document(
        source.id,
        title="Retrieval implementation notes",
        content="Hybrid retrieval uses pgvector plus text ranking.",
        embedding=[0.9, 0.1, 0.0],
    )

    with patch("hermione.query.service.embed_query", new_callable=AsyncMock) as embed:
        embed.return_value = [1.0, 0.0, 0.0]
        first_page = await search_page("hybrid retrieval", limit=1, offset=0)
        second_page = await search_page("hybrid retrieval", limit=1, offset=1)

    assert first_page.total_count >= 2
    assert second_page.total_count == first_page.total_count
    assert second_page.limit == 1
    assert second_page.offset == 1
    assert isinstance(second_page.search_latency_ms, int)
    assert len(first_page.results) == 1
    assert len(second_page.results) == 1
    assert second_page.results[0].document_id != first_page.results[0].document_id
