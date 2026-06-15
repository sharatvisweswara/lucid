"""Graph service tests — entity storage, deduplication, links, and retrieval."""

import uuid
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from hermione.db import async_session
from hermione.graph.service import (
    compute_document_links,
    delete_orphan_entities,
    get_document_entities,
    get_document_links,
    get_entities,
    get_entity_documents,
    upsert_entities,
)
from hermione.ingest.acquire import acquire_note
from hermione.ingest.service import ingest_and_process, reprocess_document
from hermione.llm import SummaryResult
from hermione.models.knowledge import Document, DocumentStatus, Link, Source


def _unique(base: str) -> str:
    """Return a unique name to avoid cross-test interference in the shared database."""
    return f"{base}_{uuid.uuid4().hex[:8]}"


async def _make_document(session, title: str = "Test Doc") -> uuid.UUID:
    """Insert a minimal ready document for use in graph tests."""
    result = await session.execute(select(Source).where(Source.name == "note"))
    source = result.scalar_one_or_none()
    if source is None:
        source = Source(name="note")
        session.add(source)
        await session.flush()

    doc = Document(
        title=title,
        content_type="text/plain",
        source_id=source.id,
        status=DocumentStatus.ready,
        normalized_content=f"Content for {title}.",
    )
    session.add(doc)
    await session.flush()
    return doc.id


async def test_upsert_entities_creates_new():
    """New entities are inserted."""
    name_org = _unique("OpenAI")
    name_prod = _unique("GPT4")
    async with async_session() as session:
        doc_id = await _make_document(session)
        entities = [
            {"name": name_org, "type": "organization", "description": "AI company"},
            {"name": name_prod, "type": "product", "description": None},
        ]
        result = await upsert_entities(session, doc_id, entities)
        await session.commit()

    assert len(result) == 2
    names = {e.name for e in result}
    assert name_org in names
    assert name_prod in names


async def test_upsert_entities_deduplicates_by_name_type():
    """Inserting the same (name, type) twice yields a single entity row."""
    name = _unique("Python")
    async with async_session() as session:
        doc_id = await _make_document(session)
        e = {"name": name, "type": "product", "description": "Programming language"}
        await upsert_entities(session, doc_id, [e])
        await session.commit()

    async with async_session() as session:
        doc_id2 = await _make_document(session, title="Doc 2")
        # Same name with different case — should still deduplicate
        e2 = {"name": name.upper(), "type": "product", "description": None}
        await upsert_entities(session, doc_id2, [e2])
        await session.commit()

    # Only one entity row for this unique name
    results = await get_entities(query=name)
    product_entities = [e for g in results if g.entity_type == "product" for e in g.entities]
    assert len(product_entities) == 1, f"Expected 1 entity, got {product_entities}"


async def test_upsert_entities_cross_document_sharing():
    """Two documents mentioning the same entity share a single entity row."""
    name = _unique("Alice")
    ents = [{"name": name, "type": "person", "description": "Engineer"}]

    async with async_session() as session:
        doc1 = await _make_document(session, "Doc A")
        doc2 = await _make_document(session, "Doc B")
        result = await upsert_entities(session, doc1, ents)
        await upsert_entities(session, doc2, ents)
        entity_id = result[0].id
        await session.commit()

    # One entity row
    results = await get_entities(query=name)
    matched = [e for g in results for e in g.entities if e.name == name]
    assert len(matched) == 1

    # Two document-entity links for this entity
    docs = await get_entity_documents(entity_id)
    assert len(docs) == 2


async def test_upsert_entities_empty_list():
    """Empty entity list is a no-op."""
    async with async_session() as session:
        doc_id = await _make_document(session)
        result = await upsert_entities(session, doc_id, [])
        await session.commit()

    assert result == []


async def test_compute_document_links_creates_same_topic():
    """Documents with ≥2 shared entities get a same-topic link."""
    n1, n2 = _unique("Kubernetes"), _unique("Docker")
    shared = [
        {"name": n1, "type": "product", "description": None},
        {"name": n2, "type": "product", "description": None},
    ]

    async with async_session() as session:
        doc1 = await _make_document(session, "Cloud Guide")
        doc2 = await _make_document(session, "Container Intro")
        await upsert_entities(session, doc1, shared)
        await upsert_entities(session, doc2, shared)
        links_created = await compute_document_links(session, doc1)
        await session.commit()

    assert links_created >= 1

    # Verify a link from doc1 to doc2 exists
    async with async_session() as session:
        lk = (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == doc1,
                    Link.to_document_id == doc2,
                    Link.link_type == "same-topic",
                )
            )
        ).scalar_one_or_none()
        assert lk is not None
        assert lk.score is not None and 0 < lk.score <= 1.0


async def test_compute_document_links_below_threshold():
    """Documents sharing only 1 entity do not get linked."""
    name = _unique("Solo")
    async with async_session() as session:
        doc1 = await _make_document(session, "Doc X")
        doc2 = await _make_document(session, "Doc Y")
        solo = {"name": name, "type": "project", "description": None}
        await upsert_entities(session, doc1, [solo])
        await upsert_entities(session, doc2, [solo])
        links_created = await compute_document_links(session, doc1)
        await session.commit()

    assert links_created == 0


async def test_compute_document_links_no_duplicates():
    """Re-running compute_document_links doesn't create duplicate links."""
    n1, n2 = _unique("Rust"), _unique("MemSafety")
    shared = [
        {"name": n1, "type": "project", "description": None},
        {"name": n2, "type": "product", "description": None},
    ]
    async with async_session() as session:
        doc1 = await _make_document(session, "Rust Book")
        doc2 = await _make_document(session, "Rust Guide")
        await upsert_entities(session, doc1, shared)
        await upsert_entities(session, doc2, shared)
        await compute_document_links(session, doc1)
        second_run = await compute_document_links(session, doc1)
        await session.commit()

    assert second_run == 0


async def test_get_entities_returns_for_document():
    """get_document_entities returns only entities for the specified document."""
    n1, n2 = _unique("EntityA"), _unique("EntityB")
    async with async_session() as session:
        doc_id = await _make_document(session)
        await upsert_entities(
            session,
            doc_id,
            [
                {"name": n1, "type": "person", "description": None},
                {"name": n2, "type": "organization", "description": None},
            ],
        )
        await session.commit()

    # These entities must appear in the document's entity list
    ents = await get_document_entities(doc_id)
    names = {e.name for e in ents}
    assert n1 in names
    assert n2 in names
    assert len(ents) == 2


async def test_get_entities_filters_by_type():
    """get_entities filters correctly by entity_type."""
    person_name = _unique("Bob")
    product_name = _unique("GraphQL")
    async with async_session() as session:
        doc_id = await _make_document(session)
        await upsert_entities(
            session,
            doc_id,
            [
                {"name": person_name, "type": "person", "description": None},
                {"name": product_name, "type": "product", "description": None},
            ],
        )
        await session.commit()

    persons = await get_entities(query=person_name, entity_type="person")
    assert len(persons) == 1
    assert persons[0].entity_type == "person"
    assert [e.name for e in persons[0].entities] == [person_name]


async def test_get_entities_filters_by_name_query():
    """get_entities filters by substring in name."""
    suffix = uuid.uuid4().hex[:8]
    async with async_session() as session:
        doc_id = await _make_document(session)
        await upsert_entities(
            session,
            doc_id,
            [
                {"name": f"Machine_{suffix}", "type": "product", "description": None},
                {"name": f"Deep_{suffix}", "type": "product", "description": None},
                {"name": f"SQL_{suffix}", "type": "product", "description": None},
            ],
        )
        await session.commit()

    # all three are products → one group containing three entities
    results = await get_entities(query=suffix)
    entities = [e for g in results for e in g.entities]
    assert len(entities) == 3


async def test_get_entities_omits_orphaned_rows():
    """Entity listings exclude rows no longer linked to any document."""
    orphan_name = _unique("OrphanedEntity")
    async with async_session() as session:
        doc_id = await _make_document(session)
        await upsert_entities(
            session,
            doc_id,
            [{"name": orphan_name, "type": "organization", "description": None}],
        )
        doc = await session.get(Document, doc_id)
        assert doc is not None
        await session.delete(doc)
        await session.flush()
        await delete_orphan_entities(session)
        await session.commit()

    results = await get_entities(query=orphan_name)
    assert results == []


async def test_get_document_entities():
    """get_document_entities returns entities for a specific document only."""
    n1, n2 = _unique("Unique"), _unique("Other")
    async with async_session() as session:
        doc1 = await _make_document(session, "Doc 1")
        doc2 = await _make_document(session, "Doc 2")
        ent1 = {"name": n1, "type": "product", "description": None}
        ent2 = {"name": n2, "type": "product", "description": None}
        await upsert_entities(session, doc1, [ent1])
        await upsert_entities(session, doc2, [ent2])
        await session.commit()

    ents1 = await get_document_entities(doc1)
    ents2 = await get_document_entities(doc2)
    assert any(e.name == n1 for e in ents1)
    assert all(e.name != n2 for e in ents1)
    assert any(e.name == n2 for e in ents2)


async def test_get_entity_documents():
    """get_entity_documents returns the correct documents for an entity."""
    name = _unique("Shared")
    async with async_session() as session:
        doc1 = await _make_document(session, "First")
        doc2 = await _make_document(session, "Second")
        entities = await upsert_entities(
            session, doc1, [{"name": name, "type": "project", "description": None}]
        )
        await upsert_entities(
            session, doc2, [{"name": name, "type": "project", "description": None}]
        )
        entity_id = entities[0].id
        await session.commit()

    docs = await get_entity_documents(entity_id)
    assert len(docs) == 2
    doc_ids = {d.document_id for d in docs}
    assert doc1 in doc_ids
    assert doc2 in doc_ids


async def test_get_document_links():
    """get_document_links returns outgoing and incoming links."""
    n1, n2 = _unique("TopicA"), _unique("TopicB")
    shared = [
        {"name": n1, "type": "project", "description": None},
        {"name": n2, "type": "project", "description": None},
    ]
    async with async_session() as session:
        doc1 = await _make_document(session, "Source Doc")
        doc2 = await _make_document(session, "Target Doc")
        await upsert_entities(session, doc1, shared)
        await upsert_entities(session, doc2, shared)
        await compute_document_links(session, doc1)
        await session.commit()

    links1 = await get_document_links(doc1)
    links2 = await get_document_links(doc2)

    # doc1 should have an outgoing link to doc2
    assert any(lk.direction == "outgoing" and lk.other_document_id == doc2 for lk in links1)
    # doc2 should see it as incoming
    assert any(lk.direction == "incoming" and lk.other_document_id == doc1 for lk in links2)


# --- Pipeline integration ---


def _fake_embeddings(texts):
    return [[0.1] * 768 for _ in texts]


@pytest.fixture
def _mock_ai_with_entities():
    with (
        patch("hermione.ingest.service.embed_texts", new_callable=AsyncMock) as mock_embed,
        patch("hermione.ingest.service.summarize", new_callable=AsyncMock) as mock_sum,
        patch("hermione.ingest.service.extract_entities", new_callable=AsyncMock) as mock_ent,
    ):
        mock_embed.side_effect = _fake_embeddings
        mock_sum.return_value = SummaryResult(summary="Test summary.", abstract=None)
        mock_ent.return_value = [
            {"name": _unique("Python"), "type": "project", "description": "Programming language"},
            {"name": _unique("SQLAlchemy"), "type": "product", "description": "ORM library"},
        ]
        yield mock_embed, mock_sum, mock_ent


@pytest.mark.usefixtures("_mock_ai_with_entities")
async def test_ingest_pipeline_extracts_entities():
    """Entity extraction runs as part of ingest and persists entities."""
    note_text = "Python with SQLAlchemy is great for database access."
    acquired = acquire_note(note_text, title="Test Note")
    doc_id, status = await ingest_and_process(acquired, source_name="note", note_text=note_text)

    assert status == DocumentStatus.ready

    # Verify via the document-scoped query
    ents = await get_document_entities(doc_id)
    assert len(ents) == 2
    types = {e.entity_type for e in ents}
    assert "project" in types
    assert "product" in types


@pytest.mark.usefixtures("_mock_ai_with_entities")
async def test_ingest_entity_failure_does_not_fail_document():
    """Entity extraction errors do not change document status to failed."""
    with patch("hermione.ingest.service.extract_entities", new_callable=AsyncMock) as mock_ent:
        mock_ent.side_effect = RuntimeError("LLM unavailable")
        with (
            patch("hermione.ingest.service.embed_texts", new_callable=AsyncMock) as mock_emb,
            patch("hermione.ingest.service.summarize", new_callable=AsyncMock) as mock_sum,
        ):
            mock_emb.side_effect = _fake_embeddings
            mock_sum.return_value = SummaryResult(summary="Summary.", abstract=None)
            acquired = acquire_note("Some content", title="Note")
            doc_id, status = await ingest_and_process(
                acquired, source_name="note", note_text="Some content"
            )

    assert status == DocumentStatus.ready

    async with async_session() as session:
        doc = await session.get(Document, doc_id)
        assert doc.status == DocumentStatus.ready


async def test_reprocess_document_replaces_document_entities():
    """Reprocessing removes stale document-entity links before adding new ones."""
    with (
        patch("hermione.ingest.service.embed_texts", new_callable=AsyncMock) as mock_embed,
        patch("hermione.ingest.service.summarize", new_callable=AsyncMock) as mock_sum,
        patch("hermione.ingest.service.extract_entities", new_callable=AsyncMock) as mock_ent,
    ):
        mock_embed.side_effect = _fake_embeddings
        mock_sum.return_value = SummaryResult(summary="Summary.", abstract=None)
        mock_ent.return_value = [
            {"name": _unique("LegacyProject"), "type": "project", "description": None},
            {"name": _unique("LegacyProduct"), "type": "product", "description": None},
        ]

        note_text = "Original note content."
        acquired = acquire_note(note_text, title="Reprocess Note")
        doc_id, status = await ingest_and_process(
            acquired,
            source_name="note",
            note_text=note_text,
        )

        assert status == DocumentStatus.ready
        original_names = {e.name for e in await get_document_entities(doc_id)}
        assert len(original_names) == 2

        mock_ent.return_value = [
            {"name": _unique("FreshOrg"), "type": "organization", "description": None}
        ]
        await reprocess_document(doc_id)

    updated_entities = await get_document_entities(doc_id)
    updated_names = {e.name for e in updated_entities}
    assert len(updated_entities) == 1
    assert updated_names.isdisjoint(original_names)
