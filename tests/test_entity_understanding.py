import json
import uuid

import pytest
from sqlalchemy import select

from hermione.db import async_session
from hermione.models.knowledge import DocumentEntity, Entity, EntityAlias
from hermione.understanding.entities import extract_mentions, reject_reason
from hermione.understanding.identity import publish_mentions
from hermione.understanding.views import model_view


def response(key, values):
    return {"done": True, "done_reason": "stop", "message": {"content": json.dumps({key: values})}}


class Runtime:
    def __init__(self, candidates, kinds=None):
        self.candidates, self.kinds = candidates, kinds or {}
        self.calls = []

    async def entity_candidates(self, source):
        self.calls.append(source)
        return response("candidates", self.candidates)

    async def verify_entity_candidates(self, source, candidates):
        return response(
            "verdicts",
            [
                {"id": x["id"], "kind": self.kinds.get(x["name"], x["kind"]), "role": x["role"]}
                for x in candidates
            ],
        )


def candidate(name, kind="organization", evidence=None):
    return {"name": name, "kind": kind, "role": None, "evidence": evidence or name}


@pytest.mark.parametrize(
    "name,kind,source,reason",
    [
        ("u001", "organization", "https://u001.example.test/track", "unsupported_evidence"),
        ("206-555-1212", "location", "Call 206-555-1212", "phone_number"),
        ("parents@example.test", "person", "To parents@example.test", "contact_address"),
        ("APP-7293100ZXQ", "product", "Application ID : APP-7293100ZXQ", "identifier"),
        ("23/NOV/2026", "event", "Generated 23/NOV/2026", "date_or_amount"),
    ],
)
def test_nonentities_do_not_pass_literal_support(name, kind, source, reason):
    assert reject_reason(candidate(name, kind), model_view(source)) == reason


def test_real_named_digit_brand_and_original_links_preserved():
    text = "3M supplies [Acme](https://u001.example.test). From: <a@example.test>"
    view = model_view(text)
    assert reject_reason(candidate("3M"), view) is None
    assert "u001" not in view.text
    assert "<a@example.test>" in view.text
    assert "https://u001.example.test" in text


async def test_semantic_verification_rejects_generic_category_without_renaming():
    runtime = Runtime(
        [candidate("Food Storage", "product"), candidate("Acme")],
        {"Food Storage": "generic_category"},
    )
    result = await extract_mentions("Acme delivered Food Storage", runtime)
    assert [x["name"] for x in result["mentions"]] == ["Acme"]
    assert result["rejected"] == [{"name": "Food Storage", "reason": "generic_category"}]
    assert result["mentions"][0]["identity"]["status"] == "unresolved"


async def test_incomplete_model_output_publishes_no_candidates():
    class Capped(Runtime):
        async def entity_candidates(self, source):
            return {
                "done": True,
                "done_reason": "length",
                "message": {"content": '{"candidates":['},
            }

    report = await extract_mentions("Acme", Capped([]))
    assert report["status"] == "partial"
    assert report["mentions"] == []
    assert report["windows"][0]["code"] == "entity_window_failed"


async def test_verifier_cannot_drop_ids_or_invent_names():
    class Missing(Runtime):
        async def verify_entity_candidates(self, source, candidates):
            return response("verdicts", [])

    report = await extract_mentions("Acme", Missing([candidate("Acme")]))
    assert report["mentions"] == []
    assert report["status"] == "partial"


async def test_cancellation_propagates():
    import asyncio

    class Cancelled(Runtime):
        async def entity_candidates(self, source):
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await extract_mentions("Acme", Cancelled([]))


async def test_complete_multiwindow_coverage_and_deduplication():
    class Window(Runtime):
        async def entity_candidates(self, source):
            self.calls.append(source)
            return response("candidates", [candidate("Acme")] if "Acme" in source else [])

    runtime = Window([])
    report = await extract_mentions("x " * 4000 + "Acme", runtime)
    assert report["status"] == "succeeded"
    assert len(runtime.calls) >= 2
    assert report["mentions"][0]["source_span"] == [8000, 8004]


async def test_model_window_limit_is_partial():
    report = await extract_mentions("x " * 5000, Runtime([]), max_windows=1)
    assert report["status"] == "partial"
    assert not report["coverage"]["complete"]


async def test_identity_resolution_is_source_local_idempotent_and_respects_explicit_aliases():
    from hermione.ingest.service import _get_or_create_source
    from hermione.models.knowledge import Document, DocumentStatus

    async with async_session() as session:
        source_id = await _get_or_create_source(session, "note")
        docs = [
            Document(
                id=uuid.uuid4(),
                source_id=source_id,
                content_type="text/plain",
                title="Identity test",
                status=DocumentStatus.ready,
            )
            for _ in range(3)
        ]
        session.add_all(docs)
        await session.flush()
        reports = []
        for doc in docs[:2]:
            report = await extract_mentions("Alex", Runtime([candidate("Alex", "person")]))
            await publish_mentions(session, doc.id, report, "source-v1")
            reports.append(report)
        assert (
            reports[0]["mentions"][0]["identity"]["entity_id"]
            != reports[1]["mentions"][0]["identity"]["entity_id"]
        )
        assert all(x["mentions"][0]["identity"]["status"] == "document_local" for x in reports)
        first_id = reports[0]["mentions"][0]["identity"]["entity_id"]
        await publish_mentions(session, docs[0].id, reports[0], "source-v1")
        row = await session.scalar(
            select(DocumentEntity).where(DocumentEntity.document_id == docs[0].id)
        )
        assert row.mention_count == 1
        assert json.loads(row.context)["generation"] == "source-v1"
        assert row.entity_id == first_id
        session.add(
            EntityAlias(
                canonical_entity_id=first_id,
                name="Alexander",
                name_key="alexander",
                entity_type="person",
            )
        )
        await session.flush()
        third = await extract_mentions("Alexander", Runtime([candidate("Alexander", "person")]))
        await publish_mentions(session, docs[2].id, third, "source-v1")
        assert third["mentions"][0]["identity"] == {"status": "curated", "entity_id": first_id}
        # An empty validated rerun removes the old model-generated mention, not the alias history.
        await publish_mentions(session, docs[0].id, {"mentions": []}, "source-v2")
        assert await session.get(Entity, first_id) is not None
        assert (
            await session.scalar(
                select(DocumentEntity).where(DocumentEntity.document_id == docs[0].id)
            )
            is None
        )


async def test_runtime_uses_grammar_and_url_free_view(monkeypatch):
    import httpx

    from hermione.config import settings
    from hermione.understanding.runtime import LocalRuntime

    monkeypatch.setattr(settings, "understanding_enabled", False)
    monkeypatch.setattr(settings, "understanding_base_url", "http://localhost:11434")
    sent = []

    async def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=response("candidates", []))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await extract_mentions(
            "Read [Acme](https://u001.example.test)", LocalRuntime(client)
        )
    assert result["status"] == "succeeded"
    assert "u001" not in sent[0]["messages"][-1]["content"]
    assert sent[0]["format"]["properties"]["candidates"]["maxItems"] == 8
    assert sent[0]["keep_alive"] == 0
    assert sent[0]["options"]["num_ctx"] == 8192


async def test_entity_only_retry_does_not_need_classifier_or_summary(monkeypatch):
    from hermione.config import settings
    from hermione.ingest.acquire import acquire_note
    from hermione.ingest.normalize import NormalizedDocument
    from hermione.ingest.service import _get_or_create_source, store_evidence
    from hermione.models.knowledge import Document, DocumentStatus, UnderstandingRun
    from hermione.understanding.evidence import build_envelope
    from hermione.understanding.service import (
        get_understanding,
        process_understanding,
        queue_understanding,
    )

    monkeypatch.setattr(settings, "understanding_enabled", True)
    async with async_session() as session:
        doc = Document(
            id=uuid.uuid4(),
            source_id=await _get_or_create_source(session, "note"),
            content_type="text/plain",
            title="Acme",
            status=DocumentStatus.ready,
        )
        session.add(doc)
        await session.flush()
        await store_evidence(
            session,
            doc,
            build_envelope(
                acquire_note("Acme", "Original"), NormalizedDocument("Acme", None), source="note"
            ),
        )
        doc_id = doc.id
        run_id = await queue_understanding(session, doc_id, requested_stage="entities")
        await session.commit()
    await process_understanding(
        run_id, requested_stage="entities", runtime=Runtime([candidate("Acme")])
    )
    result = await get_understanding(doc_id)
    assert result["status"] == "succeeded"
    assert result["report"]["classification"]["status"] == "not_requested"
    mention = result["report"]["entities"]["mentions"][0]
    assert mention["identity"]["status"] == "document_local"
    assert "raw" not in result["report"]["entities"]["windows"][0]
    assert "verification_raw" not in result["report"]["entities"]["windows"][0]
    async with async_session() as session:
        assert await session.scalar(
            select(DocumentEntity).where(DocumentEntity.document_id == doc_id)
        )

        assert (await session.get(UnderstandingRun, run_id)).report["entities"]["windows"][0][
            "raw"
        ]
    async with async_session() as session:
        await queue_understanding(session, doc_id, retry=True, requested_stage="entities")
        await session.commit()

    class Unavailable(Runtime):
        async def entity_candidates(self, source):
            raise TimeoutError()

    await process_understanding(run_id, requested_stage="entities", runtime=Unavailable([]))
    retried = await get_understanding(doc_id)
    assert retried["status"] == "partial"
    assert retried["report"]["entities"]["retained_previous"]
    assert (
        retried["report"]["entities"]["mentions"][0]["identity"]["entity_id"]
        == mention["identity"]["entity_id"]
    )
    async with async_session() as session:
        assert await session.scalar(
            select(DocumentEntity).where(DocumentEntity.document_id == doc_id)
        )

    async with async_session() as session:
        await queue_understanding(session, doc_id, retry=True, requested_stage="entities")
        await session.commit()

    class Superseded(Runtime):
        async def entity_candidates(self, source):
            async with async_session() as session:
                document = await session.get(Document, doc_id)
                document.evidence_generation = "a" * 64
                await session.commit()
            return await super().entity_candidates(source)

    await process_understanding(
        run_id, requested_stage="entities", runtime=Superseded([candidate("Acme")])
    )
    async with async_session() as session:
        assert (await session.get(UnderstandingRun, run_id)).status == "stale"
        unchanged = await session.scalar(
            select(DocumentEntity).where(DocumentEntity.document_id == doc_id)
        )
        assert unchanged.entity_id == mention["identity"]["entity_id"]


def test_name_is_anchored_inside_its_supporting_quote():
    from hermione.understanding.entities import supporting_spans

    text = "Acme appeared earlier. Acme delivered the order."
    name_span, _ = supporting_spans(
        candidate("Acme", evidence="Acme delivered the order."), model_view(text)
    )
    assert name_span == [text.index("Acme delivered"), text.index("Acme delivered") + 4]


def test_unique_source_context_can_ground_a_reformatted_quote_without_guessing():
    from hermione.understanding.entities import ground_candidate

    view = model_view('From field: "Acme" sent this notice.')
    grounded, origin = ground_candidate(candidate("Acme", evidence="Acme sent this notice"), view)
    assert origin == "source_literal_context"
    assert reject_reason(grounded, view) is None
    assert grounded["evidence"] in view.text
    absent, origin = ground_candidate(candidate("Invented Co", evidence="Invented Co"), view)
    assert reject_reason(absent, view) == "unsupported_evidence"
    ambiguous, _ = ground_candidate(
        candidate("Acme", evidence="Acme invented explanation"),
        model_view("Acme sent it. Other Acme received it."),
    )
    assert (
        reject_reason(ambiguous, model_view("Acme sent it. Other Acme received it."))
        == "unsupported_evidence"
    )


def test_name_fragments_inside_other_words_are_not_mentions():
    assert (
        reject_reason(candidate("Acme", evidence="DataAcmeTag"), model_view("DataAcmeTag"))
        == "unsupported_evidence"
    )


async def test_selection_limit_is_distinct_from_incomplete_source_processing():
    from hermione.understanding.entities import LIMIT

    names = [f"Acme Company {chr(65 + index)}" for index in range(LIMIT)]
    report = await extract_mentions(". ".join(names), Runtime([candidate(name) for name in names]))
    assert report["status"] == "succeeded"
    assert report["coverage"]["complete"]
    assert report["coverage"]["candidate_limit_reached"]
    assert len(report["mentions"]) == LIMIT


def test_reader_anchors_use_actual_part_occurrence_and_structured_substrings():
    from hermione.understanding.evidence import SourceEnvelope, TextPart
    from hermione.understanding.validation import mention_anchors

    source = SourceEnvelope(
        source="note",
        title="Original",
        raw_sha256="x",
        structured={"a": {"from": "Other"}, "from": '"Acme" <a@example.test>'},
        parts=(
            TextPart("first", "Acme footer", "/first"),
            TextPart("second", "🙂 Acme delivered.", "/second"),
        ),
    )
    start = source.analysis_text.index("Acme delivered")
    anchor = mention_anchors({"source_span": [start, start + 4]}, source)[0]
    assert anchor["part_id"] == "second"
    assert anchor["start"] == 2
    assert anchor["end"] == 6
    start = source.analysis_text.index("Acme")
    assert mention_anchors({"source_span": [start, start + 4]}, source) == [
        {"pointer": "/structured/from"}
    ]


async def test_curated_same_name_ambiguity_is_not_arbitrarily_merged():
    from hermione.ingest.service import _get_or_create_source
    from hermione.models.knowledge import Document, DocumentStatus, EntityCurationEvent

    async with async_session() as session:
        source = await _get_or_create_source(session, "note")
        docs = [
            Document(
                id=uuid.uuid4(),
                source_id=source,
                content_type="text/plain",
                title="Alex",
                status=DocumentStatus.ready,
            )
            for _ in range(3)
        ]
        session.add_all(docs)
        await session.flush()
        prior_ids = []
        for doc in docs[:2]:
            record = await extract_mentions("Alex", Runtime([candidate("Alex", "person")]))
            await publish_mentions(session, doc.id, record, "source")
            identity = record["mentions"][0]["identity"]["entity_id"]
            prior_ids.append(identity)
        assert prior_ids[0] != prior_ids[1]
        for identity in prior_ids:
            session.add(
                EntityCurationEvent(
                    operation="alias_added", canonical_entity_id=identity, payload={}
                )
            )
        await session.flush()
        third = await extract_mentions("Alex", Runtime([candidate("Alex", "person")]))
        await publish_mentions(session, docs[2].id, third, "source")
        assert third["mentions"][0]["identity"]["entity_id"] not in prior_ids
        assert third["mentions"][0]["identity"]["status"] == "document_local"
