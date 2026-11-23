"""Original structured/text evidence across input modes, using model doubles."""

import uuid
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select

from hermione.db import async_session
from hermione.ingest import service
from hermione.ingest.acquire import AcquiredContent, acquire_note
from hermione.ingest.normalize import NormalizedDocument
from hermione.ingest.streams import github, jira, slack
from hermione.llm import SummaryResult
from hermione.models.knowledge import Document, DocumentStatus, EvidenceVersion
from hermione.understanding.evidence import SourceEnvelope, TextPart, build_envelope


@pytest.fixture
def models(monkeypatch):
    embed = AsyncMock(side_effect=lambda texts: [[0.1] * 768 for _ in texts])
    monkeypatch.setattr(service, "embed_texts", embed)
    monkeypatch.setattr(
        service,
        "summarize",
        AsyncMock(
            return_value=SummaryResult(summary="Generated summary", abstract="Generated abstract")
        ),
    )
    monkeypatch.setattr(service, "derive_title", AsyncMock(return_value="Generated title"))
    monkeypatch.setattr(service, "extract_entities", AsyncMock(return_value=[]))
    monkeypatch.setattr(
        service, "clean_email_markdown", AsyncMock(return_value="Only display text")
    )
    return embed


async def snapshot(document_id):
    async with async_session() as session:
        doc = await session.get(Document, document_id)
        row = await session.scalar(
            select(EvidenceVersion).where(
                EvidenceVersion.document_id == document_id,
                EvidenceVersion.generation == doc.evidence_generation,
            )
        )
        return SourceEnvelope.from_dict(row.payload)


def test_snapshot_detaches_metadata_and_does_not_forward_transport_secrets():
    acquired = AcquiredContent(
        b"source",
        "text/plain",
        "Source title",
        {"password": "never-model-input"},
        structured={"status": "open"},
    )
    envelope = build_envelope(acquired, NormalizedDocument("Original", None), source="custom")
    generation = envelope.generation
    acquired.structured["status"] = "closed"
    assert envelope.structured["status"] == "open"
    assert envelope.generation == generation
    assert "never-model-input" not in envelope.analysis_text


def test_duplicate_parts_are_rejected():
    acquired = acquire_note("source")
    acquired.text_parts = (TextPart("body", "one", "/one"), TextPart("body", "two", "/two"))
    with pytest.raises(ValueError, match="unique"):
        build_envelope(acquired, NormalizedDocument("source", None), source="note")


@pytest.mark.usefixtures("models")
async def test_email_source_survives_generative_cleanup_and_title_replacement():
    acquired = AcquiredContent(
        b"Original order AX-0042 with two items",
        "text/plain",
        "Original subject",
        {"email_body_source": "plain"},
        structured={"subject": "Original subject"},
    )
    document_id, status = await service.ingest_and_process(acquired, "email")
    assert status == DocumentStatus.ready
    evidence = await snapshot(document_id)
    assert "AX-0042" in evidence.analysis_text
    assert evidence.title == "Original subject"
    async with async_session() as session:
        doc = await session.get(Document, document_id)
        assert doc.normalized_content == "Only display text"
        assert doc.title == "Generated title"
    await service.reprocess_document(document_id)
    assert (await snapshot(document_id)).to_dict() == evidence.to_dict()


@pytest.mark.usefixtures("models")
async def test_note_reprocessing_uses_raw_text_and_idempotent_snapshot():
    acquired = acquire_note("Original note NX-0007", "Original title")
    document_id, _ = await service.ingest_and_process(
        acquired, "note", note_text="Original note NX-0007"
    )
    before = await snapshot(document_id)
    async with async_session() as session:
        doc = await session.get(Document, document_id)
        doc.normalized_content = "Modified display"
        await session.commit()
    await service.reprocess_document(document_id)
    assert (await snapshot(document_id)).generation == before.generation
    async with async_session() as session:
        assert (
            await session.get(Document, document_id)
        ).normalized_content == "Original note NX-0007"
        assert await session.scalar(select(func.count()).select_from(EvidenceVersion)) == 1


def issue(assignee="Ada"):
    return {
        "key": "PROJ-42",
        "fields": {
            "summary": "Ship a release",
            "status": {"name": "Open"},
            "assignee": {"displayName": assignee},
            "description": "Order AX-0042 is attached",
            "comment": {
                "total": 2,
                "comments": [
                    {
                        "id": "17",
                        "created": "2026-11-22",
                        "author": {"displayName": "Lin"},
                        "body": {
                            "content": [{"content": [{"content": [{"text": "Booking BK-14"}]}]}]
                        },
                    }
                ],
            },
        },
    }


def test_jira_retains_typed_fields_description_nested_comments_and_partial_coverage():
    acquired = jira._issue_to_acquired_content("https://example.invalid", issue())
    envelope = build_envelope(acquired, NormalizedDocument("display", None), source="jira")
    assert envelope.declared_classes == ()
    assert envelope.assertions == {}
    assert envelope.structured["assignee"] == "Ada"
    assert envelope.parts[0].text == "Order AX-0042 is attached"
    assert envelope.parts[1].text == "Booking BK-14"
    assert envelope.parts[1].author == "Lin"
    assert envelope.parts[1].id == "comment:17"
    assert envelope.coverage["comments"] == "acquired_page"
    assert envelope.coverage["comments_total"] == 2


async def test_structured_only_update_invalidates_evidence_without_reembedding(models):
    acquired = jira._issue_to_acquired_content("https://example.invalid", issue())
    document_id, _ = await service.ingest_and_process(acquired, "jira")
    before = await snapshot(document_id)
    calls = models.call_count
    changed = jira._issue_to_acquired_content("https://example.invalid", issue("Grace"))
    await service.update_document_source_meta(document_id, changed.meta, acquired=changed)
    after = await snapshot(document_id)
    assert before.generation != after.generation
    assert before.parts == after.parts
    assert after.structured["assignee"] == "Grace"
    assert models.call_count == calls


def test_github_keeps_raw_body_and_does_not_claim_comments_were_fetched():
    acquired = github._pr_to_acquired_content(
        "owner/project",
        {
            "number": 12,
            "title": "Release 2",
            "body": "Original release v2.1",
            "state": "open",
            "user": {"login": "author"},
            "token": "not-allowlisted",
        },
    )
    envelope = build_envelope(acquired, NormalizedDocument("display", None), source="github")
    assert envelope.parts[0].text == "Original release v2.1"
    assert envelope.structured["number"] == 12
    assert envelope.coverage["comments"] == "not_fetched"
    assert "not-allowlisted" not in envelope.analysis_text


def test_file_snapshot_binds_deterministic_text_to_canonical_structure():
    acquired = AcquiredContent(
        b"PDF bytes", "application/pdf", "Invoice", {}, structured={"filename": "invoice.pdf"}
    )
    first = build_envelope(
        acquired, NormalizedDocument("Invoice AX-12", {"pages": [1]}), source="file"
    )
    changed = build_envelope(
        acquired, NormalizedDocument("Invoice AX-12", {"pages": [1, 2]}), source="file"
    )
    assert first.canonical_sha256 != changed.canonical_sha256
    assert first.generation != changed.generation
    assert first.parts[0].text == "Invoice AX-12"


def test_parsed_page_support_is_retained_without_guessing_ambiguous_spans():
    from hermione.understanding.validation import anchors

    acquired = AcquiredContent(b"PDF bytes", "application/pdf", "Invoice", {})
    normalized = NormalizedDocument(
        "Invoice AX-12. Total 12.",
        {
            "texts": [
                {"text": "Invoice AX-12.", "prov": [{"page_no": 3}]},
                {"text": "12", "prov": [{"page_no": 4}]},
            ]
        },
    )
    source = build_envelope(acquired, normalized, source="file")
    assert anchors("AX-12", source)[0]["pages"] == [3]
    assert all(location["pointer"] != "/texts/1" for location in source.locations)


@pytest.mark.usefixtures("models")
async def test_structured_input_with_no_text_is_still_ingestable():
    acquired = AcquiredContent(
        b"",
        "text/plain",
        "Issue",
        {},
        structured={"status": "open"},
        text_parts=(),
        declared_classes=("commerce.order",),
    )
    document_id, status = await service.ingest_and_process(acquired, "custom")
    assert status == DocumentStatus.ready
    assert (await snapshot(document_id)).parts == ()


async def test_slack_passes_original_messages_to_shared_ingestion(monkeypatch):
    from types import SimpleNamespace

    from hermione.models.knowledge import TriageDisposition

    stream = SimpleNamespace(id=uuid.uuid4(), config={})
    row = SimpleNamespace(
        message_ref={"channel_id": "C1", "root_ts": "1", "team_id": "T1"},
        external_id="thread-1",
        content_hash=None,
        document_id=None,
    )
    messages = [{"ts": "1", "text": "Original order AX-42", "user": "U1"}]
    monkeypatch.setattr(slack, "_claim_pending", AsyncMock(return_value=[row]))
    monkeypatch.setattr(slack, "_fetch_thread", AsyncMock(return_value=messages))
    monkeypatch.setattr(slack, "_is_participating", lambda *a: True)
    monkeypatch.setattr(slack, "_is_automated_noise", lambda *a: False)
    monkeypatch.setattr(
        slack,
        "_summarize",
        AsyncMock(
            return_value=slack.SlackSummary(
                text="A generated summary without the order ID", labels=["decision"]
            )
        ),
    )
    monkeypatch.setattr(
        slack, "_summary_disposition", lambda *a: (TriageDisposition.indexed, "test")
    )
    ingest = AsyncMock(return_value=uuid.uuid4())
    monkeypatch.setattr(slack, "upsert_stream_item", ingest)
    monkeypatch.setattr(slack, "write_ledger_entry", AsyncMock())
    await slack._process_pending(stream, "fake-token", "U1")
    acquired = ingest.call_args.args[0]
    assert acquired.text_parts[0].text == messages[0]["text"]
    assert b"AX-42" in acquired.raw_bytes
    assert b"generated summary" not in acquired.raw_bytes
