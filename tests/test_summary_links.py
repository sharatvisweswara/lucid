"""Synthetic summary regressions; no personal email content or live inference."""

import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from lucid.api.app import app
from lucid.api.schemas import AnswerResponse, Citation, DocumentSummary, SearchResultModel
from lucid.db import async_session
from lucid.docs.service import get_document, query_library, query_processing_queue
from lucid.llm import summarize
from lucid.models.knowledge import (
    Document,
    DocumentStatus,
    Source,
    Stream,
    StreamKind,
    StreamMode,
    Summary,
)
from lucid.summary_text import clean_summary_text


@pytest.mark.parametrize("long", [False, True])
async def test_generated_summaries_omit_destinations_even_when_model_ignores_prompt(long):
    tracking_url = "https://tracking.example.test/delivery?token=" + "x" * 450
    raw = json.dumps(
        {
            "summary": f"Case 001 was delivered {tracking_url}",
            "abstract": f"Delivery completed.\n\n- [Case 001]({tracking_url}) was delivered.",
        }
    )
    response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=raw))])
    with (
        patch("lucid.llm._get_client"),
        patch("lucid.llm._chat_completion", AsyncMock(return_value=response)) as completion,
    ):
        result = await summarize("Delivery completed. " * (200 if long else 25))

    assert result.summary == "Case 001 was delivered"
    assert result.abstract == (
        "Delivery completed.\n\n- Case 001 was delivered." if long else None
    )
    prompt = completion.call_args.kwargs["messages"][0]["content"]
    assert "Do not include links or URLs" in prompt
    assert "Preserve source links" not in prompt


def test_saved_summary_api_projection_is_clean():
    result = DocumentSummary(
        summary="Delivered https://tracking.example.test/long-token",
        abstract="- [Delivery report](https://tracking.example.test/report).",
    )
    assert result.summary == "Delivered"
    assert result.abstract == "- Delivery report."


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Delivered https://example.test/report.", "Delivered."),
        ("Report: https://example.test/r?x=1&y=2; ready!", "Report:; ready!"),
        ("Read https://example.test/one and https://example.test/two today.", "Read and today."),
        ("Read https://example.test/one https://example.test/two today.", "Read today."),
        ("Complete (https://example.test/report).", "Complete."),
        ("See https://example.test/a_(b), then proceed.", "See, then proceed."),
        ("See <https://example.test/report>, then proceed.", "See, then proceed."),
        ("See &lt;https://example.test/report&gt;.", "See."),
        (r"See \<https://example.test/report\>.", "See."),
        (r"Delivered https:\/\/example.test/report.", "Delivered."),
        ("Delivered www.example.test/report.", "Delivered."),
        ('Delivered "https://example.test/report".', "Delivered."),
        ("Delivered **https://example.test/report**.", "Delivered."),
        ("Delivered `https://example.test/report`.", "Delivered."),
        ("Delivered _https://example.test/report_.", "Delivered."),
        ("Contact <mailto:team@example.test>.", "Contact."),
        ("Call <tel:+15550100000>.", "Call."),
        (
            "**Status**: [Case 001](https://example.test/r?token=abc) complete.",
            "**Status**: Case 001 complete.",
        ),
        ('[Case (001)](https://example.test/a_(b) "Title (report)").', "Case (001)."),
        ("[**Report [case]**](<https://example.test/a> 'Report').", "**Report [case]**."),
        ('[Report](<https://example.test/a(b> "Case (001)").', "Report."),
        ('[Report](\n  https://example.test/r\n  "Delivery report"\n).', "Report."),
        (r"\[Delivery report\]\(https://example.test/r\).", "Delivery report."),
        (r"[Delivery report](https://example.test/a\(b\)).", "Delivery report."),
        ("![Delivery report](https://example.test/report.png)", "Delivery report"),
        ("[Guide](../guide.md) and [Section](#delivered).", "Guide and Section."),
        ("[Report][case]\n\n[case]: https://example.test/r\n", "Report"),
        ('[Report][]\n\n[report]: <https://example.test/r> "Title"\n', "Report"),
        ('[Report]\n\n[REPORT]:\n  <https://example.test/r>\n  "Title"\n', "Report"),
        ("[Report][Case ID]\n\n[case   id]: https://example.test/r\n", "Report"),
        (r"\[Report\]\[case\]" + "\n\n[case]: https://example.test/r\n", "Report"),
        ("  - [Case 001](https://example.test/r).", "  - Case 001."),
        (
            '<a href="https://example.test/r" title="Report > status">Case 001</a> complete.',
            "Case 001 complete.",
        ),
        ("<A\n HREF='https://example.test/r'>**Report**</A>.", "**Report**."),
        ("&lt;a href=&quot;https://example.test/r&quot;&gt;Report&lt;/a&gt;.", "Report."),
        ('<img src="https://example.test/r.png" alt="Case &amp; delivery">', "Case & delivery"),
        (
            "# Delivery\n\n- Case 001 [report](https://example.test/r)\n"
            "- Complete https://example.test/r\n\n    Detail: 2 items.",
            "# Delivery\n\n- Case 001 report\n- Complete\n\n    Detail: 2 items.",
        ),
        ("https://example.test/r", None),
        ("<https://example.test/r>", None),
    ],
)
def test_summary_cleanup_preserves_labels_facts_and_markdown(text, expected):
    assert clean_summary_text(text) == expected
    assert clean_summary_text(expected) == expected  # Read projections may run twice.


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        " ",
        "Delivery complete: Case 001, 2 items; total $12.50.",
        "C++ / Python; 10:30 AM (UTC), v1.2.3 — ready!",
        "Use [brackets] and (parentheses).",
        "Use [brackets] [and more brackets] without defining a reference.",
        r"Literal \[brackets\] and \(parentheses\).",
        "**Delivered**\n\n- Case 001\n  - 2 items\n",
        "| Key | Value |\n| --- | --- |\n| Status | Delivered |",
        "<p>Delivered &amp; ready</p>",
    ],
)
def test_summary_cleanup_leaves_no_link_text_unchanged(text):
    assert clean_summary_text(text) == text


@pytest.mark.parametrize(
    ("raw", "source", "summary", "abstract"),
    [
        ("Delivered https://example.test/r", "word " * 100, "Delivered", None),
        (
            "Delivered https://example.test/r.\n\n- [Report](https://example.test/r).",
            "word " * 600,
            "Delivered.",
            "Delivered.\n\n- Report.",
        ),
        (
            '{"summary": "[Case 001](https://example.test/r)",\n'
            '"abstract": |\n  - [Delivered](https://example.test/r)\n}',
            "word " * 600,
            "Case 001",
            "- Delivered",
        ),
        ("", "Delivered https://example.test/r. " + "x" * 300, "Delivered.", None),
        (
            "",
            "https://example.test/r\nDelivered 2 items. " + "x" * 300,
            "Delivered 2 items.",
            None,
        ),
        (
            "This appears to be an email confirmation.",
            "Delivered https://example.test/r. " + "x" * 300,
            "Delivered.",
            None,
        ),
    ],
)
async def test_summary_cleanup_also_covers_raw_salvage_and_fallback(
    raw, source, summary, abstract
):
    response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=raw))])
    with (
        patch("lucid.llm._get_client"),
        patch("lucid.llm._chat_completion", AsyncMock(return_value=response)),
    ):
        result = await summarize(source)
    assert result.summary == summary
    assert result.abstract == abstract


@pytest.mark.parametrize("status", [DocumentStatus.pending, DocumentStatus.ready])
async def test_saved_summary_normal_reads_are_clean_without_writing_stored_rows(status):
    url = "https://example.test/report?token=synthetic"
    original_summary = f"Delivered {url}"
    original_abstract = f"**Delivered**\n\n- [Case 001]({url})."
    original_body = f"# Delivery\n\n[Case 001]({url})."
    async with async_session() as session:
        source = Source(name="email")
        stream = Stream(kind=StreamKind.email, mode=StreamMode.inbox, url="imap://example.test")
        session.add_all([source, stream])
        await session.flush()
        doc = Document(
            title="Delivery complete",
            status=status,
            content_type="message/rfc822",
            source_id=source.id,
            stream_id=stream.id,
            normalized_content=original_body,
            url=url,
        )
        session.add(doc)
        await session.flush()
        saved_summary = Summary(
            document_id=doc.id,
            summary=original_summary,
            abstract=original_abstract,
        )
        session.add(saved_summary)
        await session.commit()
        document_id = doc.id
        updated_at = doc.updated_at
        summary_id = saved_summary.id

    ready = status == DocumentStatus.ready
    queued = await query_processing_queue()
    assert bool(queued) == (not ready)
    for row in [
        await get_document(document_id),
        *(await query_library()),
        *queued,
    ]:
        assert row.summary == ("Delivered" if ready else None)
        assert row.abstract == ("**Delivered**\n\n- Case 001." if ready else None)
        assert row.url == url

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        detail = (await client.get(f"/api/documents/{document_id}")).json()
        library = (await client.get("/api/library")).json()["items"][0]
        processing = (await client.get("/api/processing-queue")).json()
        inbox = (await client.get("/api/inbox")).json()["items"][0]["document"]
    for row in (detail, library, *processing, inbox):
        if ready:
            assert row["summary"]["summary"] == "Delivered"
        else:
            assert row["summary"] is None
        assert row["url"] == url
    assert detail["normalized_content"] == original_body

    async with async_session() as session:
        stored = await session.get(Document, document_id)
        summary_row = await session.get(Summary, summary_id)
        assert stored.normalized_content == original_body
        assert stored.updated_at == updated_at
        assert summary_row.summary == original_summary
        assert summary_row.abstract == original_abstract


def test_summary_projection_does_not_change_search_chunks_answers_or_citations():
    link = "[Delivery report](https://example.test/r)"
    doc_id = uuid.uuid4()
    search = SearchResultModel(
        document_id=doc_id,
        title="Delivery",
        score=1,
        best_chunk=link,
        summary=link,
    )
    assert search.summary == "Delivery report"
    assert search.best_chunk == link
    answer = AnswerResponse(
        answer=link,
        citations=[Citation(document_id=doc_id, title="Delivery", summary=link, text=link)],
    )
    assert answer.answer == link
    assert answer.citations[0].summary == link
    assert answer.citations[0].text == link


@pytest.mark.parametrize(
    ("stored_summary", "displayed_summary"),
    [
        ("Case 001 [was delivered](https://tracking.example.test/r).", "Case 001 was delivered."),
        ("https://tracking.example.test/r", None),
        ("Case 001 was delivered.", "Case 001 was delivered."),
    ],
)
async def test_mcp_search_cleans_only_summary_projection(stored_summary, displayed_summary):
    from lucid.mcp.server import mcp
    from lucid.query.service import SearchResult

    source_url = "https://source.example.test/message"
    body_link = "[Delivery report](https://body.example.test/report)"
    row = SearchResult(
        document_id=uuid.uuid4(),
        title="Delivery",
        score=0.9,
        summary=stored_summary,
        best_chunk=body_link,
        source_meta={"url": source_url},
    )
    tool = next(tool.fn for tool in mcp._tool_manager._tools.values() if tool.name == "search")
    with patch("lucid.query.service.search", AsyncMock(return_value=[row])):
        rendered = await tool(query="delivery")
    expected = "### Result 1: Delivery\n**Score:** 0.9000\n"
    expected += f"**Source:** url={source_url}\n"
    if displayed_summary:
        expected += f"\n{displayed_summary}\n"
    expected += f"\n**Best match:** {body_link}\n"
    assert rendered == expected
    assert row.summary == stored_summary


async def test_mcp_answer_retains_answer_and_source_links():
    from lucid.mcp.server import mcp

    answer_text = "Read the [report](https://answer.example.test/report)."
    source_title = "[Delivery report](https://source.example.test/report)"
    result = SimpleNamespace(text=answer_text, sources=[SimpleNamespace(title=source_title)])
    tool = next(tool.fn for tool in mcp._tool_manager._tools.values() if tool.name == "answer")
    with patch("lucid.query.service.answer", AsyncMock(return_value=result)):
        rendered = await tool(question="Was it delivered?")
    assert answer_text in rendered
    assert source_title in rendered
