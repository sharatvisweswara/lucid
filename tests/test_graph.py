"""Graph service tests — entity storage, deduplication, links, and retrieval."""

import asyncio
import uuid
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import func, select, text

import hermione.graph.service as graph_service
from hermione.db import async_session
from hermione.graph.service import (
    EntityCurationError,
    add_entity_alias,
    compute_document_links,
    delete_orphan_entities,
    entity_name_key,
    get_document_entities,
    get_document_links,
    get_entities,
    get_entity_detail,
    get_entity_documents,
    list_entity_aliases,
    merge_entities,
    remove_entity_alias,
    resolve_entity_scope_id,
    upsert_entities,
)
from hermione.ingest.acquire import acquire_note
from hermione.ingest.service import ingest_and_process, reprocess_document
from hermione.llm import SummaryResult
from hermione.models.knowledge import (
    Document,
    DocumentEntity,
    DocumentStatus,
    Entity,
    EntityAlias,
    EntityCurationEvent,
    Link,
    Source,
)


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


async def _add_entities(session, document_id, *entities):
    return await upsert_entities(
        session,
        document_id,
        [
            {"name": name, "type": entity_type, "description": description}
            for name, entity_type, description in entities
        ],
    )


def test_entity_name_key_normalizes_unicode_case_and_whitespace():
    assert entity_name_key("  ＯｐｅｎＡＩ\t Labs\n") == "openai labs"


async def test_entity_search_uses_normalized_canonical_and_alias_keys():
    suffix = uuid.uuid4().hex[:8]
    canonical_name = f"  ＯｐｅｎＡＩ   Ｌａｂｓ {suffix}  "
    alias_name = f"  Ａｌｔｅｒｎａｔｅ   Ｓｐｅｌｌｉｎｇ {suffix}  "
    async with async_session() as session:
        document_id = await _make_document(session, "Normalized discovery")
        canonical = (
            await _add_entities(
                session,
                document_id,
                (canonical_name, "organization", None),
            )
        )[0]
        canonical_id = canonical.id
        await session.commit()

    await add_entity_alias(canonical_id, alias_name)

    canonical_matches = [
        entity
        for group in await get_entities(query=f"openai labs {suffix}")
        for entity in group.entities
    ]
    alias_matches = [
        entity
        for group in await get_entities(query=f"alternate spelling {suffix}")
        for entity in group.entities
    ]

    assert [entity.entity_id for entity in canonical_matches] == [canonical_id]
    assert [entity.entity_id for entity in alias_matches] == [canonical_id]


async def test_alias_lifecycle_resolves_future_extraction_and_search_once():
    canonical_name = _unique("OpenAI")
    alias_name = f"  {canonical_name.upper()}   Labs  "
    async with async_session() as session:
        first_doc = await _make_document(session, "Canonical mention")
        canonical = (
            await _add_entities(
                session,
                first_doc,
                (canonical_name, "organization", "Curated description"),
            )
        )[0]
        canonical_id = canonical.id
        await session.commit()

    alias = await add_entity_alias(canonical_id, alias_name)
    repeated = await add_entity_alias(canonical_id, alias_name.swapcase())
    assert repeated.alias_id == alias.alias_id
    assert alias.name_key == entity_name_key(alias_name)

    async with async_session() as session:
        later_doc = await _make_document(session, "Alias mention")
        resolved = (
            await _add_entities(
                session,
                later_doc,
                (alias_name, "organization", "Must not overwrite"),
                (alias_name.swapcase(), "organization", None),
            )
        )[0]
        await session.commit()

    assert resolved.id == canonical_id
    async with async_session() as session:
        mention = (
            await session.execute(
                select(DocumentEntity).where(
                    DocumentEntity.document_id == later_doc,
                    DocumentEntity.entity_id == canonical_id,
                )
            )
        ).scalar_one()
        canonical = await session.get(Entity, canonical_id)
        assert mention.mention_count == 2
        assert canonical.description == "Curated description"

    matches = [entity for group in await get_entities(query="Labs") for entity in group.entities]
    assert [entity.entity_id for entity in matches] == [canonical_id]
    assert [item.alias_id for item in await list_entity_aliases(canonical_id)] == [alias.alias_id]

    removed = await remove_entity_alias(canonical_id, alias.alias_id)
    assert removed.alias_id == alias.alias_id
    assert await list_entity_aliases(canonical_id) == []

    async with async_session() as session:
        final_doc = await _make_document(session, "Alias removed")
        new_entity = (
            await _add_entities(
                session,
                final_doc,
                (alias_name, "organization", None),
            )
        )[0]
        await session.commit()
    assert new_entity.id != canonical_id


async def test_alias_rejects_active_name_and_different_owner_conflicts():
    first_name = _unique("First")
    second_name = _unique("Second")
    async with async_session() as session:
        document_id = await _make_document(session)
        first, second = await _add_entities(
            session,
            document_id,
            (first_name, "organization", None),
            (second_name, "organization", None),
        )
        await session.commit()

    with pytest.raises(EntityCurationError, match="active entity") as active_conflict:
        await add_entity_alias(first.id, second_name)
    assert active_conflict.value.code == "alias_conflict"

    owned = await add_entity_alias(first.id, _unique("Shared spelling"))
    with pytest.raises(EntityCurationError, match="another entity") as alias_conflict:
        await add_entity_alias(second.id, owned.name)
    assert alias_conflict.value.code == "alias_conflict"


async def test_concurrent_alias_writers_leave_one_owner():
    first_name = _unique("ConcurrentFirst")
    second_name = _unique("ConcurrentSecond")
    alias_name = _unique("ConcurrentAlias")
    async with async_session() as session:
        document_id = await _make_document(session)
        first, second = await _add_entities(
            session,
            document_id,
            (first_name, "organization", None),
            (second_name, "organization", None),
        )
        await session.commit()

    outcomes = await asyncio.gather(
        add_entity_alias(first.id, alias_name),
        add_entity_alias(second.id, alias_name),
        return_exceptions=True,
    )
    assert sum(not isinstance(outcome, Exception) for outcome in outcomes) == 1
    errors = [outcome for outcome in outcomes if isinstance(outcome, EntityCurationError)]
    assert [error.code for error in errors] == ["alias_conflict"]
    async with async_session() as session:
        count = (
            await session.execute(
                select(func.count(EntityAlias.id)).where(
                    EntityAlias.name_key == entity_name_key(alias_name),
                    EntityAlias.entity_type == "organization",
                )
            )
        ).scalar_one()
    assert count == 1


async def test_concurrent_entity_create_and_alias_share_one_spelling_owner():
    alias_name = _unique("CreateAliasRace")
    async with async_session() as session:
        document_id = await _make_document(session, "Alias owner")
        target = (
            await _add_entities(
                session,
                document_id,
                (_unique("Canonical owner"), "organization", None),
            )
        )[0]
        target_id = target.id
        await session.commit()

    async def create_entity() -> int:
        async with async_session() as session:
            document_id = await _make_document(session, "Concurrent extraction")
            entity = (
                await _add_entities(
                    session,
                    document_id,
                    (alias_name, "organization", None),
                )
            )[0]
            await session.commit()
            return entity.id

    alias_outcome, created_entity_id = await asyncio.gather(
        add_entity_alias(target_id, alias_name),
        create_entity(),
        return_exceptions=True,
    )

    async with async_session() as session:
        active_ids = list(
            (
                await session.execute(
                    select(Entity.id).where(
                        Entity.name_key == entity_name_key(alias_name),
                        Entity.entity_type == "organization",
                        Entity.canonical_entity_id.is_(None),
                    )
                )
            ).scalars()
        )
        alias_rows = list(
            (
                await session.execute(
                    select(EntityAlias).where(
                        EntityAlias.name_key == entity_name_key(alias_name),
                        EntityAlias.entity_type == "organization",
                    )
                )
            ).scalars()
        )

    if isinstance(alias_outcome, EntityCurationError):
        assert alias_outcome.code == "alias_conflict"
        assert active_ids == [created_entity_id]
        assert alias_rows == []
    else:
        assert not isinstance(created_entity_id, Exception)
        assert created_entity_id == target_id
        assert active_ids == []
        assert [alias.canonical_entity_id for alias in alias_rows] == [target_id]


async def test_merge_and_extraction_use_deadlock_safe_name_lock_order(monkeypatch):
    source_name = _unique("LockOrderSource")
    target_name = _unique("LockOrderTarget")
    async with async_session() as session:
        seeded_document = await _make_document(session, "Merge lock seed")
        source, target = await _add_entities(
            session,
            seeded_document,
            (source_name, "organization", None),
            (target_name, "organization", None),
        )
        source_id, target_id = source.id, target.id
        await session.commit()

    extraction_holds_name_lock = asyncio.Event()
    merge_reached_name_locks = asyncio.Event()
    original_name_locks = graph_service._advisory_name_locks

    async def observed_name_locks(session, keys):
        merge_reached_name_locks.set()
        await original_name_locks(session, keys)

    monkeypatch.setattr(graph_service, "_advisory_name_locks", observed_name_locks)

    async def extract_while_holding_target_name_lock():
        async with async_session() as session, session.begin():
            document_id = await _make_document(session, "Concurrent extraction")
            await session.execute(
                text("select pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
                {
                    "lock_key": (
                        "hermione:entity:organization:"
                        f"{entity_name_key(target_name)}"
                    )
                },
            )
            extraction_holds_name_lock.set()
            await merge_reached_name_locks.wait()
            await _add_entities(
                session,
                document_id,
                (target_name, "organization", None),
            )
            return document_id

    async def merge_after_extraction_holds_lock():
        await extraction_holds_name_lock.wait()
        return await merge_entities(source_id, target_id)

    extracted_document_id, merged = await asyncio.wait_for(
        asyncio.gather(
            extract_while_holding_target_name_lock(),
            merge_after_extraction_holds_lock(),
        ),
        timeout=5,
    )

    assert merged.canonical_entity.entity_id == target_id
    assert [entity.entity_id for entity in await get_document_entities(extracted_document_id)] == [
        target_id
    ]


async def test_concurrent_merge_idempotency_key_conflict_is_stable():
    async with async_session() as session:
        first_document = await _make_document(session, "First idempotent merge")
        second_document = await _make_document(session, "Second idempotent merge")
        first_source, first_target = await _add_entities(
            session,
            first_document,
            (_unique("FirstIdempotencySource"), "organization", None),
            (_unique("FirstIdempotencyTarget"), "organization", None),
        )
        second_source, second_target = await _add_entities(
            session,
            second_document,
            (_unique("SecondIdempotencySource"), "organization", None),
            (_unique("SecondIdempotencyTarget"), "organization", None),
        )
        await session.commit()

    outcomes = await asyncio.gather(
        merge_entities(first_source.id, first_target.id, idempotency_key="shared-merge-key"),
        merge_entities(second_source.id, second_target.id, idempotency_key="shared-merge-key"),
        return_exceptions=True,
    )

    assert sum(not isinstance(outcome, Exception) for outcome in outcomes) == 1
    errors = [outcome for outcome in outcomes if isinstance(outcome, EntityCurationError)]
    assert [error.code for error in errors] == ["idempotency_conflict"]


async def test_merge_sums_overlap_is_idempotent_and_retains_redirect_audit():
    source_name = _unique("Open AI")
    target_name = _unique("OpenAI")
    async with async_session() as session:
        overlap = await _make_document(session, "Both spellings")
        source_only = await _make_document(session, "Source spelling")
        source = (
            await _add_entities(
                session,
                overlap,
                (source_name, "organization", None),
                (source_name, "organization", None),
            )
        )[0]
        target = (
            await _add_entities(
                session,
                overlap,
                (target_name, "organization", "Destination description"),
                (target_name, "organization", None),
                (target_name, "organization", None),
            )
        )[0]
        await _add_entities(
            session,
            source_only,
            (source_name, "organization", None),
        )
        source_id, target_id = source.id, target.id
        await session.commit()

    source_alias_name = _unique("Open AI Labs")
    source_alias = await add_entity_alias(source_id, source_alias_name)
    merged = await merge_entities(source_id, target_id, idempotency_key="merge-open-ai")
    assert merged.canonical_entity.entity_id == target_id
    assert merged.affected_document_count == 2
    assert merged.idempotent is False

    async with async_session() as session:
        source = await session.get(Entity, source_id)
        assert source is not None
        assert source.canonical_entity_id == target_id
        assert source.retired_at is not None
        overlap_rows = (
            (
                await session.execute(
                    select(DocumentEntity).where(DocumentEntity.document_id == overlap)
                )
            )
            .scalars()
            .all()
        )
        assert [(row.entity_id, row.mention_count) for row in overlap_rows] == [(target_id, 5)]
        event = (
            await session.execute(
                select(EntityCurationEvent).where(EntityCurationEvent.operation == "merge")
            )
        ).scalar_one()
        assert event.source_entity_id == source_id
        assert event.canonical_entity_id == target_id
        assert event.payload["source_document_mention_counts"][str(overlap)] == 2
        assert event.payload["destination_pre_merge_counts"][str(overlap)] == 3
        assert event.payload["affected_document_count"] == 2

    replay = await merge_entities(source_id, target_id, idempotency_key="merge-open-ai")
    assert replay.idempotent is True
    replay_without_key = await merge_entities(source_id, target_id)
    assert replay_without_key.idempotent is True
    assert replay_without_key.affected_document_count == merged.affected_document_count
    assert replay_without_key.impact_document_ids == merged.impact_document_ids
    async with async_session() as session:
        count = (
            await session.execute(
                select(DocumentEntity.mention_count).where(
                    DocumentEntity.document_id == overlap,
                    DocumentEntity.entity_id == target_id,
                )
            )
        ).scalar_one()
        assert count == 5

    assert await resolve_entity_scope_id(source_id) == target_id
    transferred_aliases = await list_entity_aliases(target_id)
    assert [(item.alias_id, item.canonical_entity_id) for item in transferred_aliases] == [
        (source_alias.alias_id, target_id)
    ]
    async with async_session() as session:
        alias_doc = await _make_document(session, "Transferred source alias")
        alias_entity = (
            await _add_entities(
                session,
                alias_doc,
                (source_alias_name, "organization", None),
            )
        )[0]
        await session.commit()
    assert alias_entity.id == target_id
    detail = await get_entity_detail(source_id)
    assert detail is not None
    assert detail.entity.entity_id == target_id
    assert detail.resolved_from_entity_id == source_id
    assert any(item.name == source_name for item in detail.aliases)

    async with async_session() as session:
        deleted = await delete_orphan_entities(session)
        await session.commit()
        assert deleted == 0
        assert await session.get(Entity, source_id) is not None


async def test_merge_affected_document_count_excludes_target_only_documents():
    source_name = _unique("Moved source")
    target_name = _unique("Existing target")
    async with async_session() as session:
        moved = await _make_document(session, "Moved document")
        target_only = await _make_document(session, "Target-only document")
        source = (
            await _add_entities(session, moved, (source_name, "project", None))
        )[0]
        target = (
            await _add_entities(session, target_only, (target_name, "project", None))
        )[0]
        source_id, target_id = source.id, target.id
        await session.commit()

    merged = await merge_entities(source_id, target_id)

    assert merged.affected_document_count == 1
    async with async_session() as session:
        event = (
            await session.execute(
                select(EntityCurationEvent).where(
                    EntityCurationEvent.operation == "merge",
                    EntityCurationEvent.source_entity_id == source_id,
                )
            )
        ).scalar_one()
        assert event.payload["affected_document_count"] == 1
        assert set(event.payload["impact_document_ids"]) == {
            str(moved),
            str(target_only),
        }


async def test_merge_validation_rejects_self_cross_type_and_incompatible_replay():
    async with async_session() as session:
        document_id = await _make_document(session)
        source, target, other, person = await _add_entities(
            session,
            document_id,
            (_unique("Source"), "organization", None),
            (_unique("Target"), "organization", None),
            (_unique("Other"), "organization", None),
            (_unique("Person"), "person", None),
        )
        await session.commit()

    for source_id, target_id, code in (
        (source.id, source.id, "invalid_merge"),
        (source.id, person.id, "type_mismatch"),
        (99999999, target.id, "entity_not_found"),
    ):
        with pytest.raises(EntityCurationError) as exc:
            await merge_entities(source_id, target_id)
        assert exc.value.code == code

    await merge_entities(source.id, target.id)
    with pytest.raises(EntityCurationError) as replay:
        await merge_entities(source.id, other.id)
    assert replay.value.code == "merge_conflict"


async def test_merge_flattens_existing_redirects_when_canonical_target_moves_again():
    async with async_session() as session:
        document_id = await _make_document(session)
        first, middle, final = await _add_entities(
            session,
            document_id,
            (_unique("First spelling"), "organization", None),
            (_unique("Middle spelling"), "organization", None),
            (_unique("Final spelling"), "organization", None),
        )
        await session.commit()

    await merge_entities(first.id, middle.id)
    await merge_entities(middle.id, final.id)

    assert await resolve_entity_scope_id(first.id) == final.id
    assert await resolve_entity_scope_id(middle.id) == final.id
    async with async_session() as session:
        first_row = await session.get(Entity, first.id)
        middle_row = await session.get(Entity, middle.id)
        assert first_row is not None
        assert middle_row is not None
        assert first_row.canonical_entity_id == final.id
        assert middle_row.canonical_entity_id == final.id


async def test_merge_reconciles_complete_directional_impact_set_and_preserves_references():
    source_name = _unique("MergeSource")
    target_name = _unique("MergeTarget")
    x_name = _unique("X")
    y_name = _unique("Y")
    z_name = _unique("Z")
    async with async_session() as session:
        stale_target = await _make_document(session, "Stale incoming target")
        stale_source = await _make_document(session, "Stale incoming source")
        new_target = await _make_document(session, "New incoming target")
        new_source = await _make_document(session, "New incoming source")
        unaffected = await _make_document(session, "Unaffected source")

        source = (
            await _add_entities(
                session,
                stale_target,
                (source_name, "project", None),
                (target_name, "project", None),
                (x_name, "project", None),
                (y_name, "project", None),
            )
        )[0]
        target = (
            await session.execute(
                select(Entity).where(Entity.name_key == entity_name_key(target_name))
            )
        ).scalar_one()
        await _add_entities(
            session,
            stale_source,
            (source_name, "project", None),
            (target_name, "project", None),
        )
        await _add_entities(
            session,
            new_target,
            (source_name, "project", None),
            (z_name, "project", None),
        )
        await _add_entities(
            session,
            new_source,
            (target_name, "project", None),
            (z_name, "project", None),
        )
        await _add_entities(
            session,
            unaffected,
            (x_name, "project", None),
            (y_name, "project", None),
        )
        await compute_document_links(session, stale_source)
        await compute_document_links(session, new_source)
        await compute_document_links(session, unaffected)
        reference = Link(
            from_document_id=stale_source,
            to_document_id=stale_target,
            link_type="references",
            score=0.42,
            evidence="explicit reference",
        )
        session.add(reference)
        await session.commit()
        reference_id = reference.id

    async with async_session() as session:
        stale = (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == stale_source,
                    Link.to_document_id == stale_target,
                    Link.link_type == "same-topic",
                )
            )
        ).scalar_one_or_none()
        newly_eligible = (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == new_source,
                    Link.to_document_id == new_target,
                    Link.link_type == "same-topic",
                )
            )
        ).scalar_one_or_none()
        unaffected_before = (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == unaffected,
                    Link.to_document_id == stale_target,
                    Link.link_type == "same-topic",
                )
            )
        ).scalar_one()
        unaffected_id = unaffected_before.id
        assert stale is not None
        assert newly_eligible is None

    merged = await merge_entities(source.id, target.id)
    assert set(merged.impact_document_ids) == {
        stale_target,
        stale_source,
        new_target,
        new_source,
    }

    async with async_session() as session:
        assert (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == stale_source,
                    Link.to_document_id == stale_target,
                    Link.link_type == "same-topic",
                )
            )
        ).scalar_one_or_none() is None
        created = (
            await session.execute(
                select(Link).where(
                    Link.from_document_id == new_source,
                    Link.to_document_id == new_target,
                    Link.link_type == "same-topic",
                )
            )
        ).scalar_one()
        assert created.score == 1.0
        assert created.evidence == "Shares 2 of 2 entities"
        assert await session.get(Link, unaffected_id) is not None
        preserved = await session.get(Link, reference_id)
        assert preserved is not None
        assert (preserved.score, preserved.evidence) == (0.42, "explicit reference")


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


async def test_ingest_and_reprocess_reconcile_both_link_directions():
    shared_names = [_unique("PipelineTopicA"), _unique("PipelineTopicB")]
    with (
        patch("hermione.ingest.service.embed_texts", new_callable=AsyncMock) as mock_embed,
        patch("hermione.ingest.service.summarize", new_callable=AsyncMock) as mock_sum,
        patch("hermione.ingest.service.extract_entities", new_callable=AsyncMock) as mock_ent,
    ):
        mock_embed.side_effect = _fake_embeddings
        mock_sum.return_value = SummaryResult(summary="Summary.", abstract=None)
        mock_ent.return_value = [
            {"name": name, "type": "project", "description": None} for name in shared_names
        ]
        first_id, _ = await ingest_and_process(
            acquire_note("First note", title="First"),
            source_name="note",
            note_text="First note",
        )
        second_id, _ = await ingest_and_process(
            acquire_note("Second note", title="Second"),
            source_name="note",
            note_text="Second note",
        )

        first_links = await get_document_links(first_id)
        second_links = await get_document_links(second_id)
        assert any(
            link.direction == "outgoing" and link.other_document_id == second_id
            for link in first_links
        )
        assert any(
            link.direction == "outgoing" and link.other_document_id == first_id
            for link in second_links
        )

        mock_ent.return_value = [
            {"name": _unique("ReplacementTopic"), "type": "project", "description": None}
        ]
        await reprocess_document(second_id)

    assert not any(
        link.link_type == "same-topic" and link.other_document_id == second_id
        for link in await get_document_links(first_id)
    )
    assert not any(
        link.link_type == "same-topic" and link.other_document_id == first_id
        for link in await get_document_links(second_id)
    )
