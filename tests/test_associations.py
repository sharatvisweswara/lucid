"""Generic source-backed suggestions and explicit human factual decisions."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from hermione.associations.builders import definitions as builders
from hermione.associations.engine import generate
from hermione.associations.indexing import synchronize
from hermione.associations.reads import confirmed_for_documents, get, list_connections
from hermione.associations.service import ReviewError, review
from hermione.config import settings
from hermione.db import async_session
from hermione.ingest.acquire import acquire_note
from hermione.ingest.normalize import NormalizedDocument
from hermione.ingest.service import _get_or_create_source, store_evidence
from hermione.models.knowledge import (
    AssociationDecision,
    AssociationObservation,
    AssociationProposal,
    ConfirmedAssociation,
    Document,
    DocumentStatus,
    UnderstandingRun,
)
from hermione.understanding.class_rules import validate_rows
from hermione.understanding.corrections import effective, project, snapshot
from hermione.understanding.evidence import build_envelope
from hermione.understanding.registry import definitions
from hermione.understanding.service import (
    correct_understanding,
    get_understanding,
    policy_generation,
    stage_generations,
)
from hermione.understanding.validation import annotate


@pytest.fixture(autouse=True)
def isolated_pilot(monkeypatch):
    monkeypatch.setattr(settings, "associations_enabled", False)
    monkeypatch.setattr(settings, "association_pilot_documents", [])
    monkeypatch.setattr(settings, "understanding_enabled", True)


async def document(class_id="commerce.order", reference="A-1", scope="Example shop", **overrides):
    spec = definitions()[class_id]
    builder = next(item for item in builders().values() if item.class_id == class_id)
    values = {key: None for key in spec.fields}
    values.update(
        {
            builder.scope_field: scope,
            builder.reference_field: reference,
            spec.children: [],
            "evidence": None,
        }
    )
    values.update(overrides)
    text = "\n".join(
        f"{key}: {value}" for key, value in values.items() if value and not isinstance(value, list)
    )
    text += "\n" + "\n".join(
        str(value) for child in values[spec.children] for value in child.values() if value
    )
    source = build_envelope(
        acquire_note(text, "Original source"), NormalizedDocument(text, None), source="note"
    )
    rows = validate_rows(annotate([values], spec, source), spec, source)
    raw = {
        "status": "succeeded",
        "selected_classes": [class_id],
        "stage_generations": stage_generations(),
        "classification": {"status": "succeeded", "labels": {}},
        "extraction": {class_id: {"status": "succeeded", "objects": rows}},
        "entities": {
            "status": "succeeded",
            "mentions": [],
            "rejected": [],
            "coverage": {"complete": True},
        },
    }
    async with async_session() as session:
        doc = Document(
            id=uuid.uuid4(),
            source_id=await _get_or_create_source(session, "note"),
            content_type="text/x-note",
            title="Generated title is not evidence",
            status=DocumentStatus.ready,
        )
        session.add(doc)
        await session.flush()
        await store_evidence(session, doc, source)
        session.add(
            UnderstandingRun(
                document_id=doc.id,
                evidence_generation=source.generation,
                policy_generation=policy_generation(),
                status="succeeded",
                report=raw,
            )
        )
        await snapshot(session, doc, raw)
        await project(session, doc, await effective(session, doc))
        await session.commit()
        return doc.id


async def approve(monkeypatch, *ids):
    monkeypatch.setattr(settings, "associations_enabled", True)
    monkeypatch.setattr(settings, "association_pilot_documents", list(ids))
    async with async_session() as session:
        for doc_id in ids:
            doc = await session.get(Document, doc_id, with_for_update=True)
            await synchronize(session, doc, await effective(session, doc))
        await session.commit()


async def run(doc_id):
    async with async_session() as session:
        result = await generate(session, doc_id)
        await session.commit()
        return result


async def cards():
    async with async_session() as session:
        return (await list_connections(session))["items"]


def decision(card, action="confirm", **kwargs):
    return {
        "action": action,
        "input_hash": card["input_hash"],
        "review_version": card["review_version"],
        "idempotency_key": str(uuid.uuid4()),
        **kwargs,
    }


async def change(doc_id, **fields):
    view = await get_understanding(doc_id)
    class_id = view["report"]["selected_classes"][0]
    return await correct_understanding(
        doc_id,
        {
            "interpretation_id": view["interpretation_id"],
            "correction_version": view["correction_version"],
            "idempotency_key": str(uuid.uuid4()),
            "operations": [
                {
                    "kind": "set",
                    "class_id": class_id,
                    "target_id": view["report"]["extraction"][class_id]["objects"][0]["object_id"],
                    "values": fields,
                }
            ],
        },
    )


@pytest.mark.parametrize("class_id", ["commerce.order", "travel.reservation"])
async def test_two_builders_share_engine_and_only_confirmation_creates_fact(monkeypatch, class_id):
    a, b = await document(class_id), await document(class_id)
    await approve(monkeypatch, a, b)
    result = await run(a)
    assert result["created"] == 1
    card = (await cards())[0]
    assert card["status"] == "suggested" and card["confirmation"] is None
    assert card["comparison"]["kind"] == "reference"
    assert all(person["source_title"] == "Original source" for person in card["participants"])
    assert all(person["passages"] for person in card["participants"])
    async with async_session() as session:
        assert await confirmed_for_documents(session, [a, b]) == []
    confirmed = await review(uuid.UUID(card["id"]), decision(card))
    assert confirmed["status"] == "confirmed" and confirmed["confirmation"]["origin"] == "user"
    async with async_session() as session:
        assert len(await confirmed_for_documents(session, [a, b])) == 1
        assert await confirmed_for_documents(session, [a]) == []  # scoped retrieval boundary
    revoked = await review(uuid.UUID(card["id"]), decision(confirmed, "revoke"))
    assert revoked["status"] == "suggested" and revoked["confirmation"] is None


@pytest.mark.parametrize(
    "scope,reference",
    [("Different merchant", "A-1"), ("Example shop", "OTHER"), ("Example shop", "a-1")],
)
async def test_reused_ids_and_case_sensitive_refs_do_not_match(monkeypatch, scope, reference):
    a, b = await document(), await document(scope=scope, reference=reference)
    await approve(monkeypatch, a, b)
    await run(a)
    assert await cards() == []


async def test_amount_or_provider_name_alone_never_matches(monkeypatch):
    a, b = (
        await document(reference=None, total="$12.00"),
        await document(reference=None, total="$12.00"),
    )
    await approve(monkeypatch, a, b)
    await run(a)
    assert await cards() == []


async def test_fuzzy_requires_independent_supported_item_and_time(monkeypatch):
    spec = definitions()["commerce.order"]
    child = {key: None for key in spec.child_fields}
    child["name"] = "Mug"
    a, b = (
        await document(reference=None, order_date="24 November", items=[child]),
        await document(reference=None, order_date="24 November", items=[child]),
    )
    # Fixture's snake-case date label does not satisfy semantic order-date validation.
    # A user explicitly supplying the role makes this assertion eligible.
    await change(a, order_date="24 November")
    await change(b, order_date="24 November")
    await approve(monkeypatch, a, b)
    await run(a)
    card = (await cards())[0]
    assert card["comparison"]["kind"] == "similarity"
    assert card["comparison"]["missing"] == ["reference_missing"]
    assert card["status"] == "suggested"


async def test_repeated_generation_and_rejected_pair_do_not_nag(monkeypatch):
    a, b = await document(), await document()
    await approve(monkeypatch, a, b)
    await run(a)
    await run(b)
    card = (await cards())[0]
    rejected = await review(uuid.UUID(card["id"]), decision(card, "reject"))
    assert rejected["status"] == "rejected"
    await run(a)
    await run(b)
    assert await cards() == []
    async with async_session() as session:
        assert await session.scalar(select(func.count()).select_from(AssociationProposal)) == 1


async def test_material_correction_withdraws_fact_before_recompute_and_undo_does_not_restore_it(
    monkeypatch,
):
    a, b = await document(), await document()
    await approve(monkeypatch, a, b)
    await run(a)
    card = (await cards())[0]
    await review(uuid.UUID(card["id"]), decision(card))
    edited = await change(a, total="$15.00")
    async with async_session() as session:
        assert await session.scalar(select(func.count()).select_from(ConfirmedAssociation)) == 0
        assert await confirmed_for_documents(session, [a, b]) == []
    await run(a)
    current = (await cards())[0]
    assert current["version"] == 2 and current["status"] == "needs_review"
    view = await get_understanding(a)
    await correct_understanding(
        a,
        {
            "interpretation_id": view["interpretation_id"],
            "correction_version": view["correction_version"],
            "idempotency_key": str(uuid.uuid4()),
            "undo_id": edited["edits"][-1]["id"],
        },
    )
    await run(a)
    current = (await cards())[0]
    assert current["id"] == card["id"] and current["status"] == "needs_review"
    assert current["confirmation"] is None


async def test_stale_and_concurrent_reviews_conflict_without_duplicate_decisions(monkeypatch):
    a, b = await document(), await document()
    await approve(monkeypatch, a, b)
    await run(a)
    card = (await cards())[0]
    results = await asyncio.gather(
        review(uuid.UUID(card["id"]), decision(card)),
        review(uuid.UUID(card["id"]), decision(card, "reject")),
        return_exceptions=True,
    )
    assert sum(isinstance(value, dict) for value in results) == 1
    assert sum(isinstance(value, ReviewError) for value in results) == 1
    async with async_session() as session:
        assert await session.scalar(select(func.count()).select_from(AssociationDecision)) == 1
    await change(a, status="delivered")
    with pytest.raises(ReviewError):
        await review(uuid.UUID(card["id"]), decision(card))


async def test_review_idempotency_and_defer(monkeypatch):
    a, b = await document(), await document()
    await approve(monkeypatch, a, b)
    await run(a)
    card = (await cards())[0]
    request = decision(
        card, "defer", defer_until=(datetime.now(UTC) + timedelta(days=7)).isoformat()
    )
    first = await review(uuid.UUID(card["id"]), request)
    second = await review(uuid.UUID(card["id"]), request)
    assert first["review_version"] == second["review_version"] == 1 and second["replayed"]
    assert await cards() == []
    with pytest.raises(ReviewError, match="idempotency_conflict"):
        await review(uuid.UUID(card["id"]), {**request, "action": "confirm"})


async def test_source_change_and_deletion_remove_current_facts(monkeypatch):
    a, b = await document(), await document()
    await approve(monkeypatch, a, b)
    await run(a)
    card = (await cards())[0]
    await review(uuid.UUID(card["id"]), decision(card))
    async with async_session() as session:
        doc = await session.get(Document, a, with_for_update=True)
        source = build_envelope(
            acquire_note("Changed source", "New"),
            NormalizedDocument("Changed source", None),
            source="note",
        )
        await store_evidence(session, doc, source)
        await session.commit()
    async with async_session() as session:
        assert await confirmed_for_documents(session, [a, b]) == []
        assert (await get(session, uuid.UUID(card["id"])))["status"] == "needs_review"
    from hermione.docs.service import delete_document

    await delete_document(a)
    async with async_session() as session:
        assert await session.scalar(select(func.count()).select_from(AssociationProposal)) == 0
        assert await session.scalar(select(func.count()).select_from(AssociationDecision)) == 0


async def test_budget_and_candidate_continuation_are_explicit(monkeypatch):
    ids = [await document() for _ in range(4)]
    await approve(monkeypatch, *ids)
    monkeypatch.setattr(settings, "association_candidate_batch", 1)
    first = await run(ids[0])
    assert first["status"] == "continuation" and first["created"] == 1
    second = await run(ids[0])
    assert second["created"] == 1
    monkeypatch.setattr(settings, "association_pilot_pair_limit", 2)
    third = await run(ids[0])
    assert third["status"] == "pilot_limit" and third["created"] == 0
    async with async_session() as session:
        row = await session.scalar(
            select(AssociationObservation).where(AssociationObservation.document_id == ids[0])
        )
        assert row.coverage["pilot_limit"] and row.coverage["pairs_omitted"] == 1


async def test_disabled_pilot_stops_assisted_reads_and_generation(monkeypatch):
    a, b = await document(), await document()
    await approve(monkeypatch, a, b)
    await run(a)
    card = (await cards())[0]
    await review(uuid.UUID(card["id"]), decision(card))
    monkeypatch.setattr(settings, "associations_enabled", False)
    assert await cards() == []
    assert (await run(a))["status"] == "disabled"
    from hermione.docs.service import get_document

    assert await get_document(a) is not None


async def test_review_http_boundary_and_restore_rejected_pair(monkeypatch):
    import httpx

    from hermione.api.app import create_app

    a, b = await document(), await document()
    await approve(monkeypatch, a, b)
    await run(a)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        card = (await client.get(f"/api/documents/{a}/associations")).json()["items"][0]
        assert (await client.get("/api/confirmed-associations")).json()["items"] == []
        response = await client.post(
            f"/api/associations/{card['id']}/review", json=decision(card, "reject")
        )
        assert response.status_code == 200
        rejected = response.json()
        assert (await client.get("/api/associations")).json()["items"] == []
        assert len((await client.get("/api/associations?state=rejected")).json()["items"]) == 1
        restored = await client.post(
            f"/api/associations/{card['id']}/review", json=decision(rejected, "restore")
        )
        assert restored.status_code == 200 and restored.json()["status"] == "suggested"
        assert (await client.get("/api/confirmed-associations")).json()["items"] == []
        invalid = await client.post(
            f"/api/associations/{card['id']}/review",
            json={**decision(restored.json()), "review_version": True},
        )
        assert invalid.status_code == 422


async def test_missing_scope_and_ambiguous_objects_have_explicit_coverage(monkeypatch):
    from hermione.associations.service import document_connections

    a = await document(scope=None)
    await approve(monkeypatch, a)
    result = await document_connections(a)
    assert result["coverage"]["objects"] == 1
    assert result["coverage"]["missing_scope"] == 1
    assert result["coverage"]["indexed_objects"] == 0


async def test_visible_limit_has_a_resumable_cursor(monkeypatch):
    ids = [await document() for _ in range(4)]
    await approve(monkeypatch, *ids)
    await run(ids[0])
    monkeypatch.setattr(settings, "association_visible_per_object", 1)
    async with async_session() as session:
        first = await list_connections(session)
        assert len(first["items"]) == 1 and first["cursor"] and first["visible_limit"]
        second = await list_connections(session, after=uuid.UUID(first["cursor"]))
        assert len(second["items"]) == 1 and second["items"][0]["id"] != first["items"][0]["id"]


async def test_deferred_expiry_reappears_and_original_retry_is_idempotent(monkeypatch):
    from hermione.models.knowledge import AssociationReview

    a, b = await document(), await document()
    await approve(monkeypatch, a, b)
    await run(a)
    card = (await cards())[0]
    request = decision(
        card, "defer", defer_until=(datetime.now(UTC) + timedelta(days=1)).isoformat()
    )
    await review(uuid.UUID(card["id"]), request)
    async with async_session() as session:
        row = await session.get(AssociationReview, uuid.UUID(card["id"]))
        row.defer_until = datetime.now(UTC) - timedelta(seconds=1)
        await session.commit()
    assert (await cards())[0]["status"] == "suggested"
    assert (await review(uuid.UUID(card["id"]), request))["replayed"]


async def test_answer_and_cached_session_cannot_keep_withdrawn_confirmation(monkeypatch):
    from unittest.mock import AsyncMock

    from hermione.associations.cache import ConnectionContextChanged
    from hermione.associations.context import answer_context
    from hermione.intelligence.service import complete_session, create_session, get_session
    from hermione.query.service import ChunkResult, answer
    from hermione.understanding.evidence import fingerprint

    a, b = await document(), await document()
    await approve(monkeypatch, a, b)
    await run(a)
    card = (await cards())[0]
    chunks = [
        ChunkResult(
            chunk_id=index + 1,
            document_id=key,
            title="Original source",
            content="Example shop A-1",
            score=1,
        )
        for index, key in enumerate([a, b])
    ]
    monkeypatch.setattr("hermione.query.service.search_chunks", AsyncMock(return_value=chunks))
    model = AsyncMock(return_value="A possible match")
    monkeypatch.setattr("hermione.llm.answer", model)
    result = await answer("Are they related?")
    assert "confirmed_connections" not in model.call_args.kwargs
    assert result.connection_context["fingerprint"] == fingerprint(None)
    cached, _ = await create_session("ask", "Are they related?")
    payload = {
        "answer": result.text,
        "citations": [{"document_id": str(a)}, {"document_id": str(b)}],
        "connection_context": result.connection_context,
    }
    await complete_session(cached.id, payload, "Possible match")
    confirmed = await review(uuid.UUID(card["id"]), decision(card))
    assert (await get_session(cached.id)).status == "failed"
    result = await answer("Are they related?")
    assert (
        model.call_args.kwargs["confirmed_connections"]["connections"][0]["confirmation"]["origin"]
        == "user"
    )
    async with async_session() as session:
        assert await answer_context(session, [a]) is None
    await review(uuid.UUID(card["id"]), decision(confirmed, "revoke"))
    await complete_session(
        cached.id, {**payload, "connection_context": result.connection_context}, "Old confirmation"
    )
    assert (await get_session(cached.id)).status == "failed"
    # A confirmation changing while the actual answer call runs is fenced, too.
    current_card = (await cards())[0]

    async def changing_model(*args, **kwargs):
        await review(uuid.UUID(card["id"]), decision(current_card))
        return "Outdated hypothesis"

    monkeypatch.setattr("hermione.llm.answer", changing_model)
    with pytest.raises(ConnectionContextChanged):
        await answer("Are they related?")


async def test_search_expansion_and_mcp_use_only_current_confirmed_pairs(monkeypatch):
    import json

    from hermione.mcp.server import confirmed_document_connections
    from hermione.models.knowledge import Link
    from hermione.query.service import QueryScope, SearchResult, _expand_with_related

    a, b = await document(), await document()
    await approve(monkeypatch, a, b)
    await run(a)
    card = (await cards())[0]
    assert json.loads(await confirmed_document_connections(str(a)))["items"] == []
    assert len(await _expand_with_related([SearchResult(a, "Seed", 1, "Text")], 5)) == 1
    confirmation = await review(uuid.UUID(card["id"]), decision(card))
    rows = await _expand_with_related([SearchResult(a, "Seed", 1, "Text")], 5)
    assert len(rows) == 2 and rows[1].confirmed_connection_ids == [card["id"]]
    scoped = await _expand_with_related(
        [SearchResult(a, "Seed", 1, "Text")], 5, scope=QueryScope(source_type="email")
    )
    assert len(scoped) == 1
    assert len(json.loads(await confirmed_document_connections(str(a)))["items"]) == 1
    await review(uuid.UUID(card["id"]), decision(confirmation, "revoke"))
    assert json.loads(await confirmed_document_connections(str(a)))["items"] == []
    async with async_session() as session:
        assert await session.scalar(select(func.count()).select_from(Link)) == 0


async def test_native_worker_commits_suggestions_and_activity_without_models(monkeypatch):
    from unittest.mock import AsyncMock

    from hermione.associations.queue import enqueue
    from hermione.models.knowledge import ActivityEvent
    from hermione.workers import app

    a, b = await document(), await document()
    await approve(monkeypatch, a, b)
    monkeypatch.setattr(
        "hermione.llm._get_client",
        lambda: (_ for _ in ()).throw(AssertionError("No inference client")),
    )
    monkeypatch.setattr(
        "hermione.understanding.runtime.LocalRuntime.classify",
        AsyncMock(side_effect=AssertionError("No classifier")),
    )
    async with app.open_async():
        async with async_session() as session:
            assert await enqueue(session, a)
            assert await enqueue(session, a)  # native queueing lock deduplicates
            await session.commit()
        await app.run_worker_async(wait=False, queues=["ingest"], concurrency=1)
        await app.run_worker_async(wait=False, queues=["ingest"], concurrency=1)
    async with async_session() as session:
        assert await session.scalar(select(func.count()).select_from(AssociationProposal)) == 1
        assert await session.scalar(select(func.count()).select_from(ConfirmedAssociation)) == 0
        journal = (
            await session.scalars(select(ActivityEvent).where(ActivityEvent.document_id == str(a)))
        ).all()
        assert any(item.stage == "relationships" for item in journal)
        assert any(item.stage == "result" and item.status == "succeeded" for item in journal)
