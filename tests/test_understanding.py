"""Generic model contracts, queue durability, provenance and generation races."""

import asyncio
import json
import uuid
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import func, select, text

from lucid.config import settings
from lucid.db import async_session
from lucid.ingest.acquire import acquire_note
from lucid.ingest.normalize import NormalizedDocument
from lucid.ingest.service import ingest_and_process
from lucid.models.knowledge import Document, DocumentStatus, Summary, UnderstandingRun
from lucid.understanding.evaluate import evaluate, windows
from lucid.understanding.evidence import build_envelope
from lucid.understanding.registry import definitions
from lucid.understanding.runtime import LocalRuntime, RuntimeFailure
from lucid.understanding.service import (
    get_understanding,
    process_understanding,
    queue_understanding,
)
from lucid.understanding.validation import objects, probabilities, strict_json


class RuntimeDouble:
    def __init__(self, selected=(), values=None):
        self.selected = selected
        self.values = values or {}
        self.calls = []

    async def entity_candidates(self, state):
        return {"done": True, "done_reason": "stop", "message": {"content": '{"candidates": []}'}}

    async def verify_entity_candidates(self, state, candidates):
        raise AssertionError("No candidates need verification in this fixture")

    async def check_classifier(self):
        return {"model": "test", "context": 8192}

    async def classify(self, state, specs):
        self.calls.append(("classify", state))
        return {
            "answers": {
                spec.id: {"noul": 0.9 if spec.id in self.selected else 0.1} for spec in specs
            }
        }

    async def extract(self, state, spec):
        self.calls.append((spec.id, state))
        return {
            "message": {"content": json.dumps({spec.id: self.values.get(spec.id, [])})},
            "done": True,
            "done_reason": "stop",
        }


def envelope(body="Order 001 for Store with a Mug"):
    acquired = acquire_note(body, "Original title")
    return build_envelope(acquired, NormalizedDocument(body, None), source="note")


def order(reference="001", item="Mug"):
    return {
        "merchant": "Store",
        "order_id": reference,
        "status": None,
        "order_date": None,
        "total": None,
        "estimated_total": None,
        "authorization_hold": None,
        "currency": None,
        "items": [
            {"name": item, "sku": None, "quantity": None, "unit_price": None, "line_total": None}
        ],
        "evidence": f"Order {reference}",
    }


@pytest.mark.parametrize("raw", ['{"a":1,"a":2}', '{"a":{"b":1,"b":2}}', '{"a":NaN}'])
def test_strict_json_rejects_duplicate_keys_and_nonfinite_values(raw):
    with pytest.raises(ValueError):
        strict_json(raw)


@pytest.mark.parametrize("score", [True, -0.1, 1.1, float("nan"), "0.9", None])
def test_native_probabilities_must_be_finite_independent_numbers(score):
    with pytest.raises(ValueError):
        probabilities({"answers": {"a": {"noul": score}}}, ["a"])


def test_object_lists_preserve_identifiers_and_child_grouping():
    spec = definitions()["commerce.order"]
    rows = objects({spec.id: [order("001", "Mug"), order("002", "Cable")]}, spec)
    assert rows[0]["order_id"] == "001"
    assert rows[1]["items"][0]["name"] == "Cable"
    wrong = order()
    wrong["order_id"] = 1
    with pytest.raises(ValueError, match="field_type"):
        objects({spec.id: [wrong]}, spec)


def test_short_summary_has_no_links_but_keeps_link_labels_and_body_links():
    from lucid.llm import SummaryResult

    result = SummaryResult(
        "Delivery complete: [order details](https://example.invalid/very-long-token) https://example.invalid/tracking",
        "Original [body link](https://example.invalid/body)",
    )
    assert result.summary == "Delivery complete: order details"
    assert result.abstract == "Original body link"


def test_windows_cover_every_character_and_respect_utf8_boundaries():
    source = "a" * 1000 + "東京" * 900 + "tail marker"
    covered = set()
    for window in windows(source, 1000, overlap=80):
        assert window["text"] == source[window["start"] : window["end"]]
        assert len(window["text"].encode()) <= 1000
        covered.update(range(window["start"], window["end"]))
    assert covered == set(range(len(source)))


def test_summary_excerpts_include_late_content_and_use_only_original_source():
    from lucid.understanding.summaries import summary_input

    quote = "Reservation BK-42 is cancelled."
    source = (
        "Start of source. "
        + "middle material " * 900
        + quote
        + " more material " * 900
        + "Release v9 shipped at the end."
    )
    report = {
        "extraction": {
            "travel.reservation": {
                "objects": [
                    {
                        "quote_supported": True,
                        "values": {
                            "evidence": quote,
                            "provider": "Fabricated value must not enter summary",
                        },
                    }
                ]
            }
        }
    }
    value, coverage = summary_input(source, report)
    assert len(value) <= 12000
    assert quote in value
    assert "Release v9 shipped at the end." in value
    assert "Fabricated value" not in value
    assert coverage["partial"] is True
    assert all(source[start:end] in value for start, end in coverage["spans"])


async def test_multiple_classes_and_objects_are_independent():
    runtime = RuntimeDouble(
        ["finance", "commerce.order", "travel.reservation"],
        {"commerce.order": [order(), order("002", "Cable")]},
    )
    result = await evaluate(
        envelope("Order 001 for Store: Mug. Order 002 for Store: Cable."), runtime
    )
    assert set(result["selected_classes"]) == {"finance", "commerce.order", "travel.reservation"}
    rows = result["extraction"]["commerce.order"]["objects"]
    assert len(rows) == 2
    assert rows[0]["support"]["order_id"][0]["part_id"] == "body"
    assert rows[1]["values"]["items"][0]["name"] == "Cable"
    assert result["extraction"]["travel.reservation"]["empty"] is True
    assert all(row["trust"] == "source_claim_unconfirmed" for row in rows)


async def test_declared_structured_class_still_extracts_available_prose():
    acquired = acquire_note("A comment mentions an additional reservation")
    acquired.declared_classes = ("travel.reservation",)
    source = build_envelope(acquired, NormalizedDocument("display", None), source="custom")
    runtime = RuntimeDouble()
    result = await evaluate(source, runtime)
    assert result["classification"]["labels"]["travel.reservation"]["probability"] == 0.1
    assert result["classification"]["labels"]["travel.reservation"]["declared"] is True
    assert ("travel.reservation", source.analysis_text) in runtime.calls
    assert result["extraction"]["travel.reservation"]["empty"] is True


async def test_one_extractor_failure_does_not_erase_other_class():
    runtime = RuntimeDouble(
        ["commerce.order", "travel.reservation"], {"commerce.order": [order()]}
    )
    original = runtime.extract

    async def extract(state, spec):
        if spec.id == "travel.reservation":
            raise RuntimeFailure("model_unavailable")
        return await original(state, spec)

    runtime.extract = extract
    result = await evaluate(envelope(), runtime)
    assert result["status"] == "partial"
    assert result["extraction"]["commerce.order"]["objects"]
    assert result["extraction"]["travel.reservation"]["status"] == "failed"
    assert result["extraction"]["travel.reservation"]["empty"] is False


async def test_native_transport_checks_8k_and_never_loads_model_during_metadata_check():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "details": {"format": "gguf"},
                "model_info": {"general.architecture": "fixture", "general.parameter_count": 1},
                "capabilities": ["decision"],
                "parameters": "num_ctx 8192\ntemperature 0",
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await LocalRuntime(client).check_classifier()
    assert result["context"] == 8192
    assert len(requests) == 1 and requests[0].url.path == "/api/show"


async def test_native_transport_refuses_wrong_context():
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200,
                json={
                    "details": {"format": "gguf"},
                    "model_info": {
                        "general.architecture": "fixture",
                        "general.parameter_count": 1,
                    },
                    "parameters": "num_ctx 2048",
                },
            )
        )
    ) as client:
        with pytest.raises(RuntimeFailure, match="context_mismatch"):
            await LocalRuntime(client).check_classifier()


@pytest.fixture
async def document(monkeypatch):
    import lucid.ingest.service as ingest
    from lucid.llm import SummaryResult

    monkeypatch.setattr(
        ingest, "embed_texts", AsyncMock(side_effect=lambda texts: [[0.1] * 768 for _ in texts])
    )
    acquired = acquire_note("Order 001 for Store: Mug")
    document_id, _ = await ingest_and_process(
        acquired, "note", note_text=acquired.raw_bytes.decode()
    )
    monkeypatch.setattr(
        "lucid.llm.summarize", AsyncMock(return_value=SummaryResult("New summary", None))
    )
    return document_id


async def queued(document_id):
    async with async_session() as session:
        run_id = await queue_understanding(session, document_id)
        await session.commit()
        return run_id


async def test_queue_and_record_are_atomic_and_duplicate_requests_are_idempotent(document):
    from lucid.ingest.service import store_evidence

    async with async_session() as session:
        doc = await session.get(Document, document)
        original = doc.ingestion_understanding_run_id
        await store_evidence(session, doc, envelope("replacement source to roll back"))
        provisional = await queue_understanding(session, document, ingestion=True)
        assert provisional != original
        await session.rollback()
    async with async_session() as session:
        doc = await session.get(Document, document)
        assert doc.ingestion_understanding_run_id == original
        assert await session.get(UnderstandingRun, provisional) is None
        assert doc.status == DocumentStatus.processing
        assert doc.ingestion_understanding_run_id is not None
        assert await session.scalar(select(func.count()).select_from(UnderstandingRun)) == 1
        assert await session.scalar(text("SELECT count(*) FROM procrastinate_jobs")) == 1
    first = await queued(document)
    assert await queued(document) == first
    async with async_session() as session:
        assert await session.scalar(text("SELECT count(*) FROM procrastinate_jobs")) == 1


async def test_processing_does_not_hold_a_document_transaction_during_inference(
    document, monkeypatch
):
    # This fixture exercises the native extractor and its recorded provenance.
    monkeypatch.setattr(settings, "__pydantic_fields_set__", settings.model_fields_set.copy())
    monkeypatch.setattr(settings, "understanding_extractor_model", "fixture-native-extractor")
    run_id = await queued(document)
    runtime = RuntimeDouble(["commerce.order"], {"commerce.order": [order()]})
    classify = runtime.classify

    async def checked(state, specs):
        async with async_session() as session:
            count = await session.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                    "AND pid <> pg_backend_pid() AND state = 'idle in transaction'"
                )
            )
            assert count == 0
        return await classify(state, specs)

    runtime.classify = checked
    await process_understanding(run_id, runtime)
    result = await get_understanding(document)
    assert result["status"] == "succeeded"
    assert result["report"]["extractor"]["model"] == settings.understanding_extractor_model
    async with async_session() as session:
        assert (
            await session.scalar(select(Summary.summary).where(Summary.document_id == document))
            == "New summary"
        )


async def test_required_analysis_failure_and_retry_preserve_indexed_source(document, monkeypatch):
    from lucid.ingest.service import ReprocessEligibility, mark_failed_document_pending
    from lucid.models.knowledge import Chunk
    from lucid.understanding.service import retry_understanding

    async def state():
        async with async_session() as session:
            doc = await session.get(Document, document)
            chunks = (
                await session.scalars(select(Chunk.id).where(Chunk.document_id == document))
            ).all()
            return doc.status, doc.ingestion_understanding_run_id, doc.evidence_generation, chunks

    status, run_id, generation, chunks = await state()
    assert status == DocumentStatus.processing and run_id and generation and chunks
    runtime = RuntimeDouble()
    runtime.entity_candidates = AsyncMock(side_effect=TimeoutError)
    await process_understanding(run_id, runtime)
    assert await state() == (DocumentStatus.failed, run_id, generation, chunks)
    assert await mark_failed_document_pending(document) == ReprocessEligibility.retry_understanding
    assert await retry_understanding(document, "all") == run_id
    assert await state() == (DocumentStatus.processing, run_id, generation, chunks)
    await process_understanding(run_id, RuntimeDouble(), request_generation=2)
    assert await state() == (DocumentStatus.ready, run_id, generation, chunks)
    report = (await get_understanding(document))["report"]
    assert report["entities"]["mentions"] == []
    assert report["selected_classes"] == []


async def test_unvisited_source_windows_have_actionable_document_failure(monkeypatch):
    from lucid.ingest import service

    monkeypatch.setattr(settings, "understanding_max_windows", 1)
    monkeypatch.setattr(
        service, "embed_texts", AsyncMock(side_effect=lambda texts: [[0.1] * 768 for _ in texts])
    )
    from lucid.llm import SummaryResult

    monkeypatch.setattr(
        "lucid.llm.summarize", AsyncMock(return_value=SummaryResult("Excerpt.", None))
    )
    body = "long source text " * 600
    document_id, status = await ingest_and_process(acquire_note(body), "note", note_text=body)
    assert status == DocumentStatus.processing
    run_id = await queued(document_id)
    await process_understanding(run_id, RuntimeDouble())
    async with async_session() as session:
        doc = await session.get(Document, document_id)
        assert doc.status == DocumentStatus.failed
        assert "smaller sections" in doc.error_message
        assert (await session.get(UnderstandingRun, run_id)).report["entities"][
            "code"
        ] == "source_window_limit"


async def test_final_projection_must_commit_before_document_becomes_ready(document, monkeypatch):
    from lucid.understanding import corrections

    run_id = await queued(document)

    async def fail_projection(session, doc, result):
        async with async_session() as reader:
            visible = await reader.get(Document, document)
            assert visible.status == DocumentStatus.processing
            assert (
                await reader.scalar(select(Summary.id).where(Summary.document_id == document))
                is None
            )
        raise RuntimeError("synthetic projection failure")

    monkeypatch.setattr(corrections, "project", fail_projection)
    with pytest.raises(RuntimeError, match="synthetic projection failure"):
        await process_understanding(run_id, RuntimeDouble(), request_generation=1)
    async with async_session() as session:
        assert (await session.get(Document, document)).status == DocumentStatus.failed
        assert (await session.get(UnderstandingRun, run_id)).status == "failed"


async def test_stale_source_cannot_publish_summary_or_results(document):
    run_id = await queued(document)
    runtime = RuntimeDouble()

    async def change_source(state, specs):
        async with async_session() as session:
            doc = await session.get(Document, document)
            doc.evidence_generation = "a" * 64
            await session.commit()
        return {"answers": {spec.id: {"noul": 0.1} for spec in specs}}

    runtime.classify = change_source
    await process_understanding(run_id, runtime)
    async with async_session() as session:
        assert (await session.get(UnderstandingRun, run_id)).status == "stale"
        assert (
            await session.scalar(select(Summary.summary).where(Summary.document_id == document))
            is None
        )


async def test_cancellation_is_recorded_and_propagates(document):
    run_id = await queued(document)
    runtime = RuntimeDouble()
    runtime.classify = AsyncMock(side_effect=asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):
        await process_understanding(run_id, runtime)
    async with async_session() as session:
        assert (await session.get(UnderstandingRun, run_id)).status == "cancelled"


async def test_model_admission_serializes_nested_tools_and_releases_on_cancellation(monkeypatch):
    from lucid.understanding.admission import model_slot

    active = peak = 0

    async def tool():
        nonlocal active, peak
        async with model_slot(timeout=1):
            active += 1
            peak = max(active, peak)
            await asyncio.sleep(0.01)
            active -= 1

    async with model_slot(interactive=True, timeout=1):
        await asyncio.gather(tool(), tool())
    assert peak == 1
    entered = asyncio.Event()

    async def cancelled():
        async with model_slot(timeout=1):
            entered.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(cancelled())
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    async with model_slot(timeout=1):
        pass


async def test_inspection_api_and_selective_retry(document):
    from lucid.api.app import app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(f"/api/documents/{document}/understanding")
        assert response.status_code == 200
        assert response.json()["status"] == "queued"
        response = await client.post(f"/api/documents/{document}/understanding/retry")
        assert response.status_code == 202
        run_id = response.json()["run_id"]
        await process_understanding(uuid.UUID(run_id), RuntimeDouble())
        result = (await client.get(f"/api/documents/{document}/understanding")).json()
        assert result["status"] == "succeeded"
        assert result["report"]["classification"]["labels"]["finance"]["decision"] == "absent"
        missing = await client.get(f"/api/documents/{uuid.uuid4()}/understanding")
        assert missing.status_code == 404


async def test_provider_assertions_and_text_merge_without_overwriting_current_fields():
    acquired = acquire_note("Booking BK-14. A historical comment said Cancelled.")
    acquired.declared_classes = ("travel.reservation",)
    acquired.structured = {"provider": "Hotel", "booking_id": "BK-14", "status": "Confirmed"}
    source = {
        "provider": "Hotel",
        "booking_id": "BK-14",
        "status": "Confirmed",
        "traveler": None,
        "start_date": None,
        "end_date": None,
        "segments": [],
        "evidence": None,
    }
    acquired.assertions = {"travel.reservation": [source]}
    runtime = RuntimeDouble(values={"travel.reservation": [{**source, "status": "Cancelled"}]})
    result = await evaluate(
        build_envelope(acquired, NormalizedDocument("", None), source="custom"), runtime
    )
    rows = result["extraction"]["travel.reservation"]["objects"]
    assert len(rows) == 1
    assert rows[0]["values"]["status"] == "Confirmed"
    assert rows[0]["conflicts"]["status"] == {"provider": "Confirmed", "model": "Cancelled"}
    assert rows[0]["support"]["status"][0]["pointer"] == "/structured/status"
    assert result["extraction"]["travel.reservation"]["empty"] is False


@pytest.mark.parametrize("requested_stage", ["summary", "extraction"])
async def test_retry_only_calls_requested_model_stage(document, requested_stage):
    import lucid.llm as llm
    from lucid.understanding.service import retry_understanding

    first = RuntimeDouble(["commerce.order"], {"commerce.order": [order()]})
    run_id = await queued(document)
    await process_understanding(run_id, first)
    summaries = llm.summarize.call_count
    await retry_understanding(document, requested_stage)
    second = RuntimeDouble(values={"commerce.order": [order()]})
    second.classify = AsyncMock(side_effect=AssertionError("Classifier must not be replayed"))
    second.check_classifier = AsyncMock(
        side_effect=AssertionError("Classifier must not be loaded")
    )
    await process_understanding(run_id, second, requested_stage=requested_stage)
    assert not second.classify.called
    assert not second.check_classifier.called
    assert len(second.calls) == (0 if requested_stage == "summary" else 1)
    assert llm.summarize.call_count == summaries + (1 if requested_stage == "summary" else 0)


async def test_reclaimed_same_native_attempt_fences_original_publisher(document):
    from datetime import UTC, datetime, timedelta

    run_id = await queued(document)
    runtime = RuntimeDouble()

    async def reclaimed(state, specs):
        async with async_session() as session, session.begin():
            run = await session.get(UnderstandingRun, run_id)
            run.started_at = datetime.now(UTC) - timedelta(
                seconds=2 * settings.understanding_run_timeout_seconds
            )
        await process_understanding(run_id, RuntimeDouble(), request_generation=1)
        raise AssertionError("Old worker resumed after a successful replacement.")

    runtime.classify = reclaimed
    await process_understanding(run_id, runtime, request_generation=1)
    async with async_session() as session:
        run = await session.get(UnderstandingRun, run_id)
        assert (run.request_generation, run.attempt, run.status) == (1, 2, "succeeded")
        assert (await session.get(Document, document)).status == DocumentStatus.ready


async def test_retried_request_fences_an_old_execution_even_with_the_same_source(document):
    from datetime import UTC, datetime, timedelta

    from lucid.understanding.service import retry_understanding

    run_id = await queued(document)
    runtime = RuntimeDouble()

    async def enqueue_new_attempt(state, specs):
        async with async_session() as session:
            run = await session.get(UnderstandingRun, run_id)
            run.started_at = datetime.now(UTC) - timedelta(
                seconds=2 * settings.understanding_run_timeout_seconds
            )
            await session.commit()
        await retry_understanding(document)
        return {"answers": {spec.id: {"noul": 0.1} for spec in specs}}

    runtime.classify = enqueue_new_attempt
    await process_understanding(run_id, runtime)
    async with async_session() as session:
        run = await session.get(UnderstandingRun, run_id)
        assert run.status == "queued"
        assert run.request_generation == 2
        assert (
            await session.scalar(select(Summary.summary).where(Summary.document_id == document))
            is None
        )
    await process_understanding(run_id, RuntimeDouble(), request_generation=2)
    assert (await get_understanding(document))["status"] == "succeeded"


async def test_completed_class_survives_cancellation_of_a_later_class(document):
    run_id = await queued(document)
    runtime = RuntimeDouble(
        ["commerce.order", "travel.reservation"], {"commerce.order": [order()]}
    )
    entered = asyncio.Event()
    original = runtime.extract

    async def extract(state, spec):
        if spec.id == "travel.reservation":
            entered.set()
            await asyncio.Event().wait()
        return await original(state, spec)

    runtime.extract = extract
    task = asyncio.create_task(process_understanding(run_id, runtime))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    result = await get_understanding(document)
    assert result["status"] == "cancelled"
    assert len(result["report"]["extraction"]["commerce.order"]["objects"]) == 1


async def test_retry_committing_during_final_publication_cannot_be_overwritten(
    document, monkeypatch
):
    from contextlib import asynccontextmanager
    from datetime import UTC, datetime, timedelta

    import lucid.understanding.service as service
    from lucid.llm import SummaryResult

    real_sessions = service.async_session
    publication_ready = False
    intercepted = False
    run_id = await queued(document)

    async def summary(envelope, report):
        nonlocal publication_ready
        # A long-running request can be retried once its durable lease is stale.
        async with real_sessions() as session:
            run = await session.get(UnderstandingRun, run_id)
            run.started_at = datetime.now(UTC) - timedelta(
                seconds=2 * settings.understanding_run_timeout_seconds
            )
            await session.commit()
        publication_ready = True
        return SummaryResult("Obsolete result", None)

    @asynccontextmanager
    async def sessions():
        nonlocal intercepted
        async with real_sessions() as session:
            if publication_ready and not intercepted:
                original_get = session.get

                async def get(model, identity, **kwargs):
                    nonlocal intercepted
                    if model is not Document or intercepted:
                        return await original_get(model, identity, **kwargs)
                    intercepted = True
                    locked, commit = asyncio.Event(), asyncio.Event()

                    async def retry():
                        async with real_sessions() as other:
                            await queue_understanding(other, document, retry=True)
                            locked.set()
                            await commit.wait()
                            await other.commit()

                    writer = asyncio.create_task(retry())
                    await asyncio.wait_for(locked.wait(), 3)
                    read = asyncio.create_task(original_get(model, identity, **kwargs))
                    try:
                        # Release the competing transaction once the old code has
                        # read its stale snapshot, or the fixed code waits on its lock.
                        async with asyncio.timeout(3):
                            while not read.done():
                                async with real_sessions() as probe:
                                    waiting = await probe.scalar(
                                        text(
                                            "SELECT count(*) FROM pg_stat_activity "
                                            "WHERE datname=current_database() "
                                            "AND wait_event_type='Lock' "
                                            "AND query LIKE '%documents%'"
                                        )
                                    )
                                if waiting:
                                    break
                                await asyncio.sleep(0.005)
                        commit.set()
                        await writer
                        return await read
                    finally:
                        commit.set()
                        await writer

                session.get = get
            yield session

    monkeypatch.setattr(service, "async_session", sessions)
    monkeypatch.setattr(service, "summarize_evidence", summary)
    await process_understanding(run_id, RuntimeDouble())
    assert intercepted
    async with real_sessions() as session:
        run = await session.get(UnderstandingRun, run_id)
        assert run.request_generation == 2
        assert run.status == "queued"
        assert (
            await session.scalar(select(Summary.summary).where(Summary.document_id == document))
            is None
        )


@pytest.fixture
async def retained_document():
    from lucid.models.knowledge import Source

    async def create(source="email", content_type="text/plain", raw=b"Order 001 for Store: Mug"):
        async with async_session() as session:
            kind = await session.scalar(select(Source).where(Source.name == source))
            if kind is None:
                kind = Source(name=source)
                session.add(kind)
                await session.flush()
            doc = Document(
                title="Generated display title",
                source_id=kind.id,
                status=DocumentStatus.ready,
                content_type=content_type,
                raw_content=raw,
                normalized_content="Cleaned display omitted the original order reference",
                source_meta={
                    "subject": "Original order subject",
                    "from": "Store@example.invalid",
                    "access_token": "not-analysis-evidence",
                },
            )
            session.add(doc)
            await session.flush()
            session.add(Summary(document_id=doc.id, summary="Existing summary"))
            await session.commit()
            return doc.id

    return create


@pytest.mark.parametrize(
    "content_type,raw",
    [
        ("text/plain", b"Order 001 for Store: Mug"),
        ("text/html", b"<html><body><p>Order 001 for Store: Mug</p></body></html>"),
    ],
)
async def test_analyze_pre_snapshot_email_uses_retained_original_and_coalesces_requests(
    retained_document, monkeypatch, content_type, raw
):
    from lucid.api.app import app
    from lucid.models.knowledge import EvidenceVersion

    identifier = await retained_document(content_type=content_type, raw=raw)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        before = (await client.get(f"/api/documents/{identifier}/understanding")).json()
        assert before["source"] is None and before["status"] == "not_requested"
        a, b = await asyncio.gather(
            *[client.post(f"/api/documents/{identifier}/understanding/retry") for _ in range(2)]
        )
        assert a.status_code == b.status_code == 202
        assert a.json()["run_id"] == b.json()["run_id"]
        after = (await client.get(f"/api/documents/{identifier}/understanding")).json()
        assert after["status"] == "queued"
        assert after["source"]["parts"][0]["text"] == "Order 001 for Store: Mug"
        assert after["source"]["title"] == "Original order subject"
        assert "Cleaned display" not in json.dumps(after["source"])
        assert "not-analysis-evidence" not in json.dumps(after["source"])
    async with async_session() as session:
        assert await session.scalar(select(func.count()).select_from(EvidenceVersion)) == 1
        assert await session.scalar(text("SELECT count(*) FROM procrastinate_jobs")) == 1
        assert await session.scalar(select(Summary.summary)) == "Existing summary"
        assert (await session.get(Document, identifier)).title == "Generated display title"


@pytest.mark.parametrize("source,raw", [("note", None), ("slack", b"Generated thread summary")])
async def test_unretained_original_is_an_explicit_conflict_not_a_backend_failure(
    retained_document, monkeypatch, source, raw
):
    from lucid.api.app import app
    from lucid.models.knowledge import EvidenceVersion

    identifier = await retained_document(source=source, raw=raw)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(f"/api/documents/{identifier}/understanding/retry")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "source_unavailable"
    assert "Reimport" in response.json()["error"]["message"]
    async with async_session() as session:
        assert await session.scalar(select(func.count()).select_from(EvidenceVersion)) == 0
        assert await session.scalar(text("SELECT count(*) FROM procrastinate_jobs")) == 0


async def test_retained_note_analysis_prepares_only_original_text(retained_document, monkeypatch):
    from lucid.understanding.service import retry_understanding

    identifier = await retained_document(source="note", content_type="text/x-note")
    await retry_understanding(identifier)
    value = await get_understanding(identifier)
    assert value["source"]["parts"][0]["text"] == "Order 001 for Store: Mug"
    assert value["source"]["title"] == ""  # Do not call a generated display title original.


async def test_changed_source_cannot_publish_a_prepared_snapshot(retained_document, monkeypatch):
    import threading

    import lucid.ingest.retained as retained
    from lucid.understanding.service import retry_understanding

    identifier = await retained_document()
    original = retained.retained_envelope
    entered, release = asyncio.Event(), threading.Event()
    loop = asyncio.get_running_loop()

    def paused(snapshot):
        loop.call_soon_threadsafe(entered.set)
        assert release.wait(3)
        return original(snapshot)

    monkeypatch.setattr(retained, "retained_envelope", paused)
    task = asyncio.create_task(retry_understanding(identifier))
    await asyncio.wait_for(entered.wait(), 3)
    try:
        async with async_session() as session:
            doc = await session.get(Document, identifier)
            doc.raw_content = b"A newer source version"
            await session.commit()
    finally:
        release.set()
    with pytest.raises(ValueError, match="source_changed"):
        await task
    value = await get_understanding(identifier)
    assert value["source"] is None
    async with async_session() as session:
        assert await session.scalar(text("SELECT count(*) FROM procrastinate_jobs")) == 0


async def test_retained_analysis_waits_for_active_source_processing(
    retained_document, monkeypatch
):
    from lucid.api.app import app

    identifier = await retained_document()
    async with async_session() as session:
        doc = await session.get(Document, identifier)
        doc.status = DocumentStatus.processing
        await session.commit()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(f"/api/documents/{identifier}/understanding/retry")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "source_processing"


def test_retained_parsed_file_uses_canonical_source_not_a_display_summary():
    from docling_core.types.doc import DocItemLabel, DoclingDocument

    from lucid.ingest.retained import retained_envelope

    document = DoclingDocument(name="Captured file")
    document.add_text(label=DocItemLabel.TEXT, text="Original order 001 and its Mug")
    value = retained_envelope(
        {
            "raw_content": b"original binary file",
            "content_type": "application/pdf",
            "source": "file",
            "canonical_json": document.model_dump(mode="json"),
            "source_meta": {"filename": "order.pdf", "access_token": "secret"},
            "normalized_content": "A generated display summary omitting the order ID",
        }
    )
    assert "Original order 001 and its Mug" in value.analysis_text
    assert "generated display" not in value.analysis_text
    assert "secret" not in value.analysis_text


async def test_personal_registry_classifies_visa_as_travel_without_extraction():
    active = definitions()
    assert set(active) == {"finance", "travel", "commerce.order", "travel.reservation"}
    assert "immigration" in active["travel"].definition.lower()
    assert "visa" in active["travel"].definition.lower()
    assert not active["travel"].extractable
    assert "applications alone are not reservations" in active["travel.reservation"].definition
    runtime = RuntimeDouble(["travel"])
    result = await evaluate(
        envelope("Your e-Visa application is saved. Complete the remaining fields within 7 days."),
        runtime,
    )
    assert result["selected_classes"] == ["travel"]
    assert result["extraction"] == {}
    assert all(name == "classify" for name, _ in runtime.calls)


async def test_superseded_policy_cannot_show_retired_labels_or_objects(document):
    run_id = await queued(document)
    async with async_session() as session:
        run = await session.get(UnderstandingRun, run_id)
        run.policy_generation = "superseded"
        run.status = "succeeded"
        run.report = {
            "selected_classes": ["engineering", "work.issue"],
            "extraction": {"work.issue": {"objects": [{"issue_id": "old-reference"}]}},
        }
        await session.commit()
    result = await get_understanding(document)
    assert result["status"] == "stale"
    assert result["report"] is None
