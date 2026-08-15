from unittest.mock import AsyncMock, patch

from hermione.db import async_session
from hermione.graph.service import merge_entities
from hermione.models.knowledge import (
    Chunk,
    Document,
    DocumentEntity,
    DocumentStatus,
    Entity,
    Link,
    Source,
    Stream,
    StreamKind,
)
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


async def test_search_scope_limits_results_by_stream_entity_and_date():
    """Scoped hybrid retrieval excludes otherwise matching documents."""
    from datetime import UTC, datetime, timedelta

    from hermione.query.service import QueryScope

    source = await _source()
    stream = Stream(kind=StreamKind.rss, url="https://example.test/scoped")
    in_scope = await _document(
        source.id,
        title="Scoped retrieval notes",
        content="RRF combines vector and full text search.",
        embedding=[1.0, 0.0, 0.0],
    )
    other = await _document(
        source.id,
        title="Other retrieval notes",
        content="RRF combines vector and full text search.",
        embedding=[1.0, 0.0, 0.0],
    )
    entity = Entity(name="Scoped project", entity_type="project")
    now = datetime.now(UTC)
    async with async_session() as session:
        session.add(stream)
        await session.flush()
        scoped_doc = await session.get(Document, in_scope.id)
        assert scoped_doc is not None
        scoped_doc.stream_id = stream.id
        scoped_doc.created_at = now
        other_doc = await session.get(Document, other.id)
        assert other_doc is not None
        other_doc.created_at = now - timedelta(days=30)
        session.add(entity)
        await session.flush()
        session.add(DocumentEntity(document_id=in_scope.id, entity_id=entity.id, mention_count=1))
        await session.commit()

    scope = QueryScope(
        stream_id=stream.id,
        entity=entity.id,
        created_from=now - timedelta(days=1),
        created_to=now + timedelta(days=1),
    )
    with patch("hermione.query.service.embed_query", new_callable=AsyncMock) as embed:
        embed.return_value = [1.0, 0.0, 0.0]
        results = await search("RRF retrieval", limit=10, scope=scope)

    assert [result.document_id for result in results] == [in_scope.id]


async def test_search_scope_resolves_retired_entity_id():
    from hermione.query.service import QueryScope

    source = await _source()
    document = await _document(
        source.id,
        title="Canonical scoped result",
        content="RRF entity scope canonical resolution.",
        embedding=[1.0, 0.0, 0.0],
    )
    async with async_session() as session:
        retired = Entity(name="Old scoped entity", entity_type="project")
        canonical = Entity(name="Canonical scoped entity", entity_type="project")
        session.add_all([retired, canonical])
        await session.flush()
        session.add(DocumentEntity(document_id=document.id, entity_id=retired.id, mention_count=1))
        retired_id, canonical_id = retired.id, canonical.id
        await session.commit()

    await merge_entities(retired_id, canonical_id)
    with patch("hermione.query.service.embed_query", new_callable=AsyncMock) as embed:
        embed.return_value = [1.0, 0.0, 0.0]
        results = await search(
            "RRF entity scope",
            limit=10,
            scope=QueryScope(entity=retired_id),
        )

    assert [result.document_id for result in results] == [document.id]
