"""User corrections, immutable evidence, retries, conflicts and shared projections."""

import asyncio
import uuid

import httpx
import pytest
from sqlalchemy import func, select

from hermione.config import settings
from hermione.db import async_session
from hermione.ingest.acquire import acquire_note
from hermione.ingest.normalize import NormalizedDocument
from hermione.ingest.service import _get_or_create_source, store_evidence
from hermione.models.knowledge import (
    CorrectionDecision,
    Document,
    DocumentStatus,
    EvidenceVersion,
    Summary,
    UnderstandingRevision,
    UnderstandingRun,
    UnderstandingState,
)
from hermione.understanding.corrections import (
    CorrectionError,
    contracts,
    effective,
    project,
    snapshot,
)
from hermione.understanding.evidence import build_envelope
from hermione.understanding.registry import definitions
from hermione.understanding.service import (
    correct_understanding,
    get_understanding,
    policy_generation,
    stage_generations,
)
from hermione.understanding.validation import annotate

CLASS = "commerce.order"


def envelope(text="Store order AA has a Mug. Store order BB has a Book."):
    return build_envelope(
        acquire_note(text, "Original"), NormalizedDocument(text, None), source="note"
    )


def report(source, refs=("AA", "BB")):
    spec = definitions()[CLASS]
    rows = []
    for ref in refs:
        values = {key: None for key in spec.fields}
        values.update(merchant="Store", order_id=ref, items=[], evidence=None)
        rows.extend(annotate([values], spec, source))
    return {
        "status": "succeeded",
        "selected_classes": [CLASS],
        "stage_generations": stage_generations(),
        "classification": {
            "status": "succeeded",
            "labels": {
                key: {"decision": "selected" if key == CLASS else "absent"}
                for key in definitions()
            },
        },
        "extraction": {CLASS: {"status": "succeeded", "objects": rows}},
        "entities": {
            "status": "succeeded",
            "mentions": [],
            "rejected": [],
            "coverage": {"complete": True},
        },
        "summary": {"status": "succeeded"},
    }


@pytest.fixture
async def source_doc(monkeypatch):
    monkeypatch.setattr(settings, "understanding_enabled", True)
    source = envelope()
    async with async_session() as session:
        doc = Document(
            id=uuid.uuid4(),
            source_id=await _get_or_create_source(session, "note"),
            content_type="text/plain",
            title="Original",
            status=DocumentStatus.ready,
        )
        session.add(doc)
        await session.flush()
        await store_evidence(session, doc, source)
        raw = report(source)
        session.add(
            UnderstandingRun(
                document_id=doc.id,
                evidence_generation=source.generation,
                policy_generation=policy_generation(),
                status="succeeded",
                report=raw,
            )
        )
        session.add(Summary(document_id=doc.id, summary="Old summary"))
        await snapshot(session, doc, raw)
        await project(session, doc, await effective(session, doc))
        await session.commit()
        return doc.id, source


def request(view, operations=None, **kwargs):
    return {
        "interpretation_id": view["interpretation_id"],
        "correction_version": view["correction_version"],
        "idempotency_key": str(uuid.uuid4()),
        "operations": operations or [],
        **kwargs,
    }


def edit(view, index=0, **values):
    return {
        "kind": "set",
        "class_id": CLASS,
        "target_id": view["report"]["extraction"][CLASS]["objects"][index]["object_id"],
        "values": values,
    }


async def publish(doc_id, source, raw):
    async with async_session() as session:
        doc = await session.get(Document, doc_id, with_for_update=True)
        await snapshot(session, doc, raw)
        await project(session, doc, await effective(session, doc))
        run = await session.scalar(
            select(UnderstandingRun).where(UnderstandingRun.document_id == doc_id)
        )
        run.report = raw
        await session.commit()


async def test_null_edit_undo_and_model_immutability(source_doc):
    doc_id, _ = source_doc
    before = await get_understanding(doc_id)
    payload = request(before, [edit(before, total=None, order_id="Saved reference")])
    after = await correct_understanding(doc_id, payload)
    row = after["report"]["extraction"][CLASS]["objects"][0]
    assert row["values"]["order_id"] == "Saved reference"
    assert row["support"]["order_id"] == []
    assert row["field_origins"]["order_id"] == "user"
    assert after["summary_stale"]
    from hermione.docs.service import get_document

    assert (await get_document(doc_id)).summary is None
    async with async_session() as session:
        original = await session.get(UnderstandingRevision, uuid.UUID(before["interpretation_id"]))
        assert original.report["extraction"][CLASS]["objects"][0]["values"]["order_id"] == "AA"
        assert (await session.scalar(select(Summary))).summary == "Old summary"
    after = await correct_understanding(doc_id, request(after, undo_id=after["edits"][-1]["id"]))
    assert after["report"]["extraction"][CLASS]["objects"][0]["values"]["order_id"] == "AA"
    assert after["edits"][0]["undone"]


async def test_idempotency_and_stale_form(source_doc):
    doc_id, _ = source_doc
    before = await get_understanding(doc_id)
    payload = request(before, [edit(before, status="ready")])
    after = await correct_understanding(doc_id, payload)
    repeated = await correct_understanding(doc_id, payload)
    assert repeated["correction_version"] == after["correction_version"] == 1
    with pytest.raises(CorrectionError, match="idempotency_conflict"):
        await correct_understanding(
            doc_id, {**payload, "operations": [edit(before, status="different")]}
        )
    with pytest.raises(CorrectionError, match="edit_conflict"):
        await correct_understanding(doc_id, request(before, [edit(before, status="late")]))


async def test_concurrent_edits_serialize(source_doc):
    doc_id, _ = source_doc
    before = await get_understanding(doc_id)
    results = await asyncio.gather(
        *[
            correct_understanding(doc_id, request(before, [edit(before, status=value)]))
            for value in ("one", "two")
        ],
        return_exceptions=True,
    )
    assert sum(isinstance(value, dict) for value in results) == 1
    assert sum(isinstance(value, CorrectionError) for value in results) == 1


async def test_same_source_retry_maps_identity_not_position(source_doc):
    doc_id, source = source_doc
    before = await get_understanding(doc_id)
    await correct_understanding(doc_id, request(before, [edit(before, status="saved")]))
    await publish(doc_id, source, report(source, ("BB", "AA")))
    view = await get_understanding(doc_id)
    rows = view["report"]["extraction"][CLASS]["objects"]
    assert [(row["values"]["order_id"], row["values"]["status"]) for row in rows] == [
        ("BB", None),
        ("AA", "saved"),
    ]
    assert view["new_analysis_available"] == []


async def test_unmapped_retry_preserves_saved_view(source_doc):
    doc_id, source = source_doc
    before = await get_understanding(doc_id)
    await correct_understanding(
        doc_id, request(before, [edit(before, order_id=None, status="saved")])
    )
    await publish(doc_id, source, report(source, ("BB",)))
    view = await get_understanding(doc_id)
    assert view["new_analysis_available"] == [CLASS]
    assert view["report"]["extraction"][CLASS]["objects"][0]["values"]["status"] == "saved"
    assert view["report"]["extraction"][CLASS]["objects"][0]["values"]["order_id"] is None


async def test_duplicate_identity_is_not_safe_mapping(source_doc):
    doc_id, source = source_doc
    before = await get_understanding(doc_id)
    await correct_understanding(doc_id, request(before, [edit(before, status="saved")]))
    await publish(doc_id, source, report(source, ("AA", "AA")))
    assert (await get_understanding(doc_id))["new_analysis_available"] == [CLASS]


async def test_add_remove_children_and_undo_creation(source_doc):
    doc_id, _ = source_doc
    before = await get_understanding(doc_id)
    child = {key: None for key in definitions()[CLASS].child_fields}
    child["name"] = "Mug"
    view = await correct_understanding(
        doc_id,
        request(
            before,
            [
                edit(before, items=[child]),
                {
                    "kind": "add",
                    "class_id": CLASS,
                    "values": {"merchant": "Other", "items": [child]},
                },
                {
                    "kind": "remove",
                    "class_id": CLASS,
                    "target_id": before["report"]["extraction"][CLASS]["objects"][1]["object_id"],
                },
            ],
        ),
    )
    assert len(view["report"]["extraction"][CLASS]["objects"]) == 2
    assert view["report"]["extraction"][CLASS]["objects"][1]["values"]["merchant"] == "Other"
    view = await correct_understanding(doc_id, request(view, undo_id=view["edits"][-1]["id"]))
    assert [
        row["values"]["order_id"] for row in view["report"]["extraction"][CLASS]["objects"]
    ] == ["AA", "BB"]


async def test_user_added_name_projection_no_fake_quote_and_removal(source_doc):
    doc_id, source = source_doc
    before = await get_understanding(doc_id)
    view = await correct_understanding(
        doc_id,
        request(
            before,
            [
                {
                    "kind": "add",
                    "class_id": "@names",
                    "values": {
                        "name": "Reader supplied name",
                        "type": "organization",
                        "role": "provider",
                    },
                }
            ],
        ),
    )
    view = await get_understanding(doc_id)
    mention = view["report"]["entities"]["mentions"][0]
    assert (
        mention["source_span"] is None and mention["support"] == [] and mention["evidence"] is None
    )
    from hermione.graph.service import get_document_entities

    assert len(await get_document_entities(doc_id)) == 1
    await publish(doc_id, source, report(source))
    view = await get_understanding(doc_id)
    assert view["report"]["entities"]["mentions"][0]["name"] == "Reader supplied name"
    await correct_understanding(
        doc_id,
        request(
            view, [{"kind": "remove", "class_id": "@names", "target_id": mention["object_id"]}]
        ),
    )
    assert await get_document_entities(doc_id) == []


async def test_categories_all_negative_filters_and_source_invalidation(source_doc):
    doc_id, source = source_doc
    before = await get_understanding(doc_id)
    view = await correct_understanding(
        doc_id,
        request(
            before,
            [
                {
                    "kind": "categories",
                    "class_id": "@categories",
                    "values": {key: False for key in definitions()},
                }
            ],
        ),
    )
    from hermione.docs.service import query_library

    assert await query_library(category=CLASS) == []
    assert view["report"]["selected_classes"] == []
    view = await correct_understanding(
        doc_id,
        request(
            view, [{"kind": "categories", "class_id": "@categories", "values": {"travel": True}}]
        ),
    )
    assert len(await query_library(category="travel")) == 1
    new_source = envelope("Different original")
    async with async_session() as session:
        doc = await session.get(Document, doc_id, with_for_update=True)
        await store_evidence(session, doc, new_source)
        await session.commit()
    view = await get_understanding(doc_id)
    assert view["needs_review"] and view["report"]["selected_classes"] == []
    assert await query_library(category="travel") == []
    with pytest.raises(CorrectionError, match="source_changed"):
        await correct_understanding(
            doc_id,
            request(
                view,
                [{"kind": "categories", "class_id": "@categories", "values": {"travel": True}}],
            ),
        )


async def test_contract_change_invalidates_only_affected_edits(source_doc, monkeypatch):
    doc_id, _ = source_doc
    before = await get_understanding(doc_id)
    await correct_understanding(doc_id, request(before, [edit(before, status="saved")]))
    import hermione.understanding.corrections as module

    original = contracts()
    monkeypatch.setattr(module, "contracts", lambda: {**original, "travel": "changed"})
    assert not (await get_understanding(doc_id))["needs_review"]
    monkeypatch.setattr(module, "contracts", lambda: {**original, CLASS: "changed"})
    view = await get_understanding(doc_id)
    assert view["needs_review"]
    assert view["report"]["extraction"][CLASS]["objects"][0]["values"]["status"] is None


@pytest.mark.parametrize(
    "operation",
    [
        {"kind": "set", "class_id": CLASS, "values": {"arbitrary": "value"}},
        {"kind": "categories", "class_id": "@categories", "values": {"unknown": True}},
        {"kind": "categories", "class_id": "@categories", "values": {"finance": 1}},
        {"kind": "add", "class_id": CLASS, "values": {"total": True}},
        {
            "kind": "add",
            "class_id": "@names",
            "values": {"name": "Store", "type": "location", "role": "merchant"},
        },
    ],
)
async def test_invalid_edits_are_atomic(source_doc, operation):
    doc_id, _ = source_doc
    view = await get_understanding(doc_id)
    if operation["kind"] == "set":
        operation = {
            **operation,
            "target_id": view["report"]["extraction"][CLASS]["objects"][0]["object_id"],
        }
    with pytest.raises(CorrectionError):
        await correct_understanding(doc_id, request(view, [operation]))
    assert (await get_understanding(doc_id))["correction_version"] == 0
    async with async_session() as session:
        assert await session.scalar(select(func.count()).select_from(CorrectionDecision)) == 0


async def test_deleted_document_cascades_private_revision_history(source_doc):
    doc_id, _ = source_doc
    view = await get_understanding(doc_id)
    await correct_understanding(doc_id, request(view, [edit(view, status="private")]))
    from hermione.docs.service import delete_document

    await delete_document(doc_id)
    async with async_session() as session:
        for model in (
            UnderstandingRevision,
            CorrectionDecision,
            UnderstandingState,
            EvidenceVersion,
        ):
            assert await session.scalar(select(func.count()).select_from(model)) == 0


async def test_api_reports_stale_conflict_and_safe_fields(source_doc):
    doc_id, _ = source_doc
    from hermione.api.app import create_app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        view = (await client.get(f"/api/documents/{doc_id}/understanding")).json()
        payload = request(view, [edit(view, status="saved")])
        response = await client.post(
            f"/api/documents/{doc_id}/understanding/corrections", json=payload
        )
        assert response.status_code == 200
        conflict = await client.post(
            f"/api/documents/{doc_id}/understanding/corrections",
            json=request(view, [edit(view, status="late")]),
        )
        assert conflict.status_code == 409
        assert "Reload" in conflict.text
        huge = await client.post(
            f"/api/documents/{doc_id}/understanding/corrections", content=b" " * 200001
        )
        assert huge.status_code == 413


async def test_summary_only_uses_corrections_and_edit_during_summary_cannot_publish(
    source_doc, monkeypatch
):
    from hermione.llm import SummaryResult
    from hermione.understanding.service import process_understanding

    doc_id, _ = source_doc
    before = await get_understanding(doc_id)
    view = await correct_understanding(doc_id, request(before, [edit(before, status="saved")]))
    async with async_session() as session:
        run = await session.scalar(
            select(UnderstandingRun).where(UnderstandingRun.document_id == doc_id)
        )
        run.status = "queued"
        run_id = run.id
        await session.commit()
    called = []

    async def summary(text, **kwargs):
        called.append(kwargs)
        current = await get_understanding(doc_id)
        await correct_understanding(
            doc_id, request(current, [edit(current, status="newer saved")])
        )
        return SummaryResult("Obsolete summary", None)

    monkeypatch.setattr("hermione.llm.summarize", summary)
    await process_understanding(run_id, requested_stage="summary")
    assert called[0]["saved_details"]["details"][CLASS][0]["status"] == "saved"
    from hermione.docs.service import get_document

    assert (await get_document(doc_id)).summary is None
    current = await get_understanding(doc_id)
    assert current["summary_stale"]
    assert (
        current["report"]["extraction"][CLASS]["objects"][0]["values"]["status"] == "newer saved"
    )
    # A later explicit refresh can publish at the new correction version.
    async with async_session() as session:
        run = await session.get(UnderstandingRun, run_id)
        run.status = "queued"
        await session.commit()
    from unittest.mock import AsyncMock

    monkeypatch.setattr(
        "hermione.llm.summarize", AsyncMock(return_value=SummaryResult("Current summary", None))
    )
    await process_understanding(run_id, requested_stage="summary")
    assert (await get_document(doc_id)).summary == "Current summary"
    assert not (await get_understanding(doc_id))["summary_stale"]
    assert (await get_understanding(doc_id))["interpretation_id"] == view["interpretation_id"]


async def test_added_class_extraction_preserves_other_stages_and_native_labels(
    source_doc, monkeypatch
):
    from hermione.understanding.evaluate import evaluate
    from hermione.understanding.service import process_understanding
    from tests.test_understanding import RuntimeDouble

    doc_id, source = source_doc
    raw = await evaluate(source, RuntimeDouble([CLASS]))
    raw.update(
        stage_generations=stage_generations(),
        entities={
            "status": "succeeded",
            "mentions": [],
            "coverage": {"complete": True},
            "rejected": [],
        },
        summary={"status": "succeeded"},
    )
    await publish(doc_id, source, raw)
    before = await get_understanding(doc_id)
    added = "travel.reservation"
    payload = request(
        before,
        [{"kind": "categories", "class_id": "@categories", "values": {added: True}}],
        extract_added=True,
    )
    view = await correct_understanding(doc_id, payload)
    assert view["queued"]
    async with async_session() as session:
        run = await session.scalar(
            select(UnderstandingRun).where(UnderstandingRun.document_id == doc_id)
        )
        run_id = run.id
    from unittest.mock import AsyncMock

    runtime = RuntimeDouble()
    runtime.entity_candidates = AsyncMock(side_effect=AssertionError("No unrelated entity work"))
    runtime.classify = AsyncMock(side_effect=AssertionError("No classifier call"))
    await process_understanding(run_id, runtime, requested_stage="extraction", class_ids=[added])
    assert not runtime.entity_candidates.called and not runtime.classify.called
    current = await get_understanding(doc_id)
    assert [call[0] for call in runtime.calls] == [added]
    assert current["report"]["classification"]["labels"][added]["decision"] == "absent"
    assert added in current["report"]["selected_classes"]
    assert current["report"]["extraction"][CLASS] == before["report"]["extraction"][CLASS]
    assert current["summary_stale"]
    assert (await correct_understanding(doc_id, payload))["correction_version"] == 1


async def test_edits_from_multiple_safe_revisions_survive_later_ambiguous_retry(source_doc):
    doc_id, source = source_doc
    before = await get_understanding(doc_id)
    await correct_understanding(doc_id, request(before, [edit(before, status="saved first")]))
    await publish(doc_id, source, report(source, ("BB", "AA")))
    second = await get_understanding(doc_id)
    await correct_understanding(doc_id, request(second, [edit(second, index=1, total="12.00")]))
    await publish(doc_id, source, report(source, ("BB",)))
    current = await get_understanding(doc_id)
    row = next(
        row
        for row in current["report"]["extraction"][CLASS]["objects"]
        if row["values"]["order_id"] == "AA"
    )
    assert row["values"]["status"] == "saved first" and row["values"]["total"] == "12.00"
    assert current["new_analysis_available"] == [CLASS]


async def test_audit_before_value_is_the_previous_user_view(source_doc):
    doc_id, _ = source_doc
    view = await get_understanding(doc_id)
    view = await correct_understanding(doc_id, request(view, [edit(view, status="first")]))
    view = await correct_understanding(doc_id, request(view, [edit(view, status="second")]))
    assert view["edits"][-1]["changes"][0]["original"]["status"] == "first"
    assert view["edits"][-1]["changes"][0]["values"]["status"] == "second"
