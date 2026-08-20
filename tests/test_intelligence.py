"""Tests for the Intelligence session service, worker, router, and model.

All DB-touching tests use the shared hermione_test database configured in
conftest.py. Endpoint tests use the ASGI test client pattern from test_api.py.
"""

import json
import uuid as _uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from hermione.api.app import app
from hermione.api.routers.intelligence import _to_chat_message_model
from hermione.db import async_session
from hermione.models.knowledge import ChatConversation, IntelligenceSession

# ---------------------------------------------------------------------------
# Model smoke test
# ---------------------------------------------------------------------------


def test_model_exists():
    """IntelligenceSession model has the expected columns including status/result."""
    assert IntelligenceSession.__tablename__ == "intelligence_sessions"
    col_names = {c.name for c in IntelligenceSession.__table__.columns}
    assert col_names >= {
        "id",
        "mode",
        "query",
        "preview",
        "status",
        "result",
        "error",
        "created_at",
        "updated_at",
        "scope",
    }


def test_chat_message_model_accepts_dict_citations():
    """Router serializer accepts JSONB-style citation dicts as well as dataclasses."""
    message = SimpleNamespace(
        id=_uuid.uuid4(),
        role="assistant",
        content="Answer",
        status="ready",
        citations=[
            {
                "document_id": str(_uuid.uuid4()),
                "title": "Doc",
                "summary": "Summary",
                "chunk_id": 7,
                "section_path": "Key takeaways",
                "page": 2,
                "order": 1,
                "text": "RRF is effective.",
            }
        ],
        tool_trace=None,
        error=None,
        created_at=None,
    )

    model = _to_chat_message_model(message)

    assert model.citations[0].title == "Doc"
    assert model.citations[0].chunk_id == 7
    assert model.citations[0].section_path == "Key takeaways"
    assert model.citations[0].page == 2
    assert model.citations[0].order == 1
    assert model.citations[0].text == "RRF is effective."


# ---------------------------------------------------------------------------
# Service layer
# ---------------------------------------------------------------------------


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_create_session_new_runs():
    """A new query inserts a pending row and signals it should run."""
    from hermione.intelligence.service import create_session

    session, should_run = await create_session("ask", "How does RRF work?")

    assert should_run is True
    assert session.status == "pending"
    assert session.query == "How does RRF work?"  # original casing preserved


async def test_create_session_reuses_ready_without_running():
    """Submitting an existing ready query reuses it and does not re-run."""
    from hermione.intelligence.service import complete_session, create_session

    first, _ = await create_session("ask", "reuse me")
    await complete_session(first.id, {"answer": "hi", "citations": []}, "hi")

    second, should_run = await create_session("ask", "reuse me")

    assert should_run is False
    assert second.id == first.id
    assert second.status == "ready"


async def test_create_session_keeps_same_query_in_distinct_scopes():
    """A scoped query must not reuse a corpus-wide session with the same text."""
    from hermione.intelligence.service import create_session

    unscoped, _ = await create_session("ask", "What changed?", {})
    scoped, should_run = await create_session("ask", "What changed?", {"entity": 7})

    assert scoped.id != unscoped.id
    assert should_run is True
    assert scoped.scope == {"entity": 7}


async def test_create_session_reuses_pending_without_running():
    """A second submit while pending attaches to the same job, no re-run."""
    from hermione.intelligence.service import create_session

    first, first_run = await create_session("search", "in flight")
    second, second_run = await create_session("search", "in flight")

    assert first_run is True
    assert second_run is False
    assert second.id == first.id


async def test_create_session_case_insensitive_dedup_bumps_recency():
    """Case-only differences dedupe; latest casing wins and recency bumps."""
    from hermione.intelligence.service import create_session

    first, _ = await create_session("search", "pgvector")
    second, should_run = await create_session("search", "PGVECTOR")

    assert second.id == first.id
    assert should_run is False
    assert second.query == "PGVECTOR"
    assert second.updated_at >= first.updated_at


async def test_create_session_failed_reruns():
    """Submitting a previously failed query resets it to pending and re-runs."""
    from hermione.intelligence.service import create_session, fail_session

    first, _ = await create_session("ask", "broke once")
    await fail_session(first.id, "boom")

    second, should_run = await create_session("ask", "broke once")

    assert second.id == first.id
    assert should_run is True
    assert second.status == "pending"
    assert second.error is None


async def test_complete_and_fail_session():
    """complete_session and fail_session set status, result, and error."""
    from hermione.intelligence.service import (
        complete_session,
        create_session,
        fail_session,
        get_session,
    )

    s, _ = await create_session("ask", "lifecycle")
    await complete_session(s.id, {"answer": "done", "citations": []}, "done")
    ready = await get_session(s.id)
    assert ready.status == "ready"
    assert ready.result == {"answer": "done", "citations": []}
    assert ready.preview == "done"

    await fail_session(s.id, "later failure")
    failed = await get_session(s.id)
    assert failed.status == "failed"
    assert failed.error == "later failure"


async def test_redo_session_resets_to_pending():
    """redo_session clears the result and flips status back to pending."""
    from hermione.intelligence.service import complete_session, create_session, redo_session

    s, _ = await create_session("search", "redo me")
    await complete_session(
        s.id,
        {"results": [], "total_count": 0, "limit": 10, "offset": 0, "search_latency_ms": 0},
        "0 results found",
    )

    redone = await redo_session(s.id)
    assert redone.status == "pending"
    assert redone.result is None


async def test_redo_session_missing_returns_none():
    """redo_session returns None for an unknown id."""
    from hermione.intelligence.service import redo_session

    assert await redo_session(_uuid.uuid4()) is None


async def test_list_recent_ordering_and_limit():
    """list_recent returns sessions newest-first, respecting the limit."""
    from hermione.intelligence.service import create_session, list_recent

    await create_session("ask", "first query")
    await create_session("search", "second query")
    await create_session("ask", "third query")

    rows = await list_recent(limit=20)
    assert rows[0].query == "third query"
    assert rows[-1].query == "first query"

    assert len(await list_recent(limit=2)) == 2


@pytest.mark.parametrize(
    "text,expected",
    [
        ("", ""),
        ("   ", ""),
        ("Hello world.", "Hello world."),
        ("First sentence. Second sentence.", "First sentence."),
        ("A" * 200, "A" * 120),
        (". starts with period", ". starts with period"),
    ],
)
def test_first_sentence(text, expected):
    """first_sentence handles degenerate and normal inputs."""
    from hermione.intelligence.service import first_sentence

    assert first_sentence(text) == expected


# ---------------------------------------------------------------------------
# Worker
# ---------------------------------------------------------------------------


async def test_worker_ask_completes_session():
    """The worker runs an ask session and stores answer + citations."""
    from hermione.intelligence.service import create_session, get_session
    from hermione.query.service import AnswerResult, DocumentSource
    from hermione.workers.intelligence import run_intelligence_session

    s, _ = await create_session("ask", "why embeddings?")
    doc_id = _uuid.uuid4()
    with patch("hermione.workers.intelligence._answer", new_callable=AsyncMock) as mock_answer:
        mock_answer.return_value = AnswerResult(
            text="Embeddings capture meaning. They power retrieval.",
            sources=[
                DocumentSource(
                    document_id=doc_id,
                    title="Embeddings 101",
                    summary="Vectors.",
                    chunk_id=42,
                    section_path="Foundations > Vectors",
                    page=3,
                    order=2,
                    text="Dense vectors embed meaning.",
                )
            ],
        )
        await run_intelligence_session(str(s.id))

    done = await get_session(s.id)
    assert done.status == "ready"
    assert done.result["answer"].startswith("Embeddings capture meaning")
    citation = done.result["citations"][0]
    assert citation["document_id"] == str(doc_id)
    assert citation["chunk_id"] == 42
    assert citation["section_path"] == "Foundations > Vectors"
    assert citation["page"] == 3
    assert citation["order"] == 2
    assert citation["text"] == "Dense vectors embed meaning."
    assert done.preview == "Embeddings capture meaning."


async def test_worker_search_completes_session():
    """The worker runs a search session and stores paginated results + metadata."""
    from hermione.intelligence.service import create_session, get_session
    from hermione.query.service import SearchPage, SearchResult
    from hermione.workers.intelligence import run_intelligence_session

    s, _ = await create_session("search", "hybrid retrieval")
    with patch(
        "hermione.workers.intelligence._search_page",
        new_callable=AsyncMock,
    ) as mock_search:
        mock_search.return_value = SearchPage(
            results=[
                SearchResult(
                    document_id=_uuid.uuid4(),
                    title="Doc",
                    score=0.9,
                    best_chunk="snippet",
                    summary="sum",
                    source_name="note",
                    content_type="text/markdown",
                )
            ],
            total_count=1,
            limit=10,
            offset=0,
            search_latency_ms=87,
        )
        await run_intelligence_session(str(s.id))

    done = await get_session(s.id)
    assert done.status == "ready"
    assert done.result["total_count"] == 1
    assert done.result["search_latency_ms"] == 87
    assert done.preview == "1 result found"


async def test_worker_records_failure():
    """A worker exception marks the session failed with the error text."""
    from hermione.intelligence.service import create_session, get_session
    from hermione.workers.intelligence import run_intelligence_session

    s, _ = await create_session("ask", "explodes")
    with patch("hermione.workers.intelligence._answer", new_callable=AsyncMock) as mock_answer:
        mock_answer.side_effect = RuntimeError("model offline")
        await run_intelligence_session(str(s.id))

    done = await get_session(s.id)
    assert done.status == "failed"
    assert "model offline" in done.error


async def test_worker_missing_session_is_noop():
    """The worker quietly returns when the session id is unknown."""
    from hermione.workers.intelligence import run_intelligence_session

    await run_intelligence_session(str(_uuid.uuid4()))  # must not raise


# ---------------------------------------------------------------------------
# API endpoints
# ---------------------------------------------------------------------------


async def test_create_endpoint_new_returns_202_and_defers(client):
    """POST sessions for a new query returns 202 and defers the worker."""
    with patch(
        "hermione.api.routers.intelligence.run_intelligence_session.defer_async",
        new_callable=AsyncMock,
    ) as defer:
        resp = await client.post(
            "/api/intelligence/sessions", json={"mode": "ask", "query": "new question"}
        )

    assert resp.status_code == 202
    body = resp.json()
    assert body["status"] == "pending"
    assert body["mode"] == "ask"
    defer.assert_awaited_once()


async def test_create_endpoint_accepts_and_returns_scope(client):
    """The typed session API carries LibraryFilters into persisted work."""
    stream_id = str(_uuid.uuid4())
    with patch(
        "hermione.api.routers.intelligence.run_intelligence_session.defer_async",
        new_callable=AsyncMock,
    ):
        resp = await client.post(
            "/api/intelligence/sessions",
            json={
                "mode": "search",
                "query": "new question",
                "scope": {
                    "stream_id": stream_id,
                    "entity": 4,
                    "from": "2026-01-01T00:00:00+00:00",
                    "to": "2026-01-31T23:59:59+00:00",
                },
            },
        )

    assert resp.status_code == 202
    scope = resp.json()["scope"]
    assert scope["stream_id"] == stream_id
    assert scope["entity"] == 4
    assert scope["from"] == "2026-01-01T00:00:00Z"
    assert scope["to"] == "2026-01-31T23:59:59Z"


async def test_create_endpoint_reuse_returns_200_no_defer(client):
    """Re-submitting a ready query returns 200 and does not defer a worker."""
    from hermione.intelligence.service import complete_session, create_session

    s, _ = await create_session("ask", "already answered")
    await complete_session(s.id, {"answer": "a", "citations": []}, "a")

    with patch(
        "hermione.api.routers.intelligence.run_intelligence_session.defer_async",
        new_callable=AsyncMock,
    ) as defer:
        resp = await client.post(
            "/api/intelligence/sessions", json={"mode": "ask", "query": "already answered"}
        )

    assert resp.status_code == 200
    assert resp.json()["status"] == "ready"
    defer.assert_not_awaited()


async def test_create_endpoint_rejects_bad_mode(client):
    """POST sessions rejects modes outside ask/search."""
    resp = await client.post("/api/intelligence/sessions", json={"mode": "chat", "query": "nope"})
    assert resp.status_code == 422


async def test_create_endpoint_rejects_empty_query(client):
    """POST sessions rejects a blank query."""
    resp = await client.post("/api/intelligence/sessions", json={"mode": "ask", "query": "   "})
    assert resp.status_code == 422


async def test_get_session_endpoint(client):
    """GET sessions/{id} returns the session; 404 for unknown ids."""
    from hermione.intelligence.service import create_session

    s, _ = await create_session("ask", "fetch me")
    resp = await client.get(f"/api/intelligence/sessions/{s.id}")
    assert resp.status_code == 200
    assert resp.json()["query"] == "fetch me"

    missing = await client.get(f"/api/intelligence/sessions/{_uuid.uuid4()}")
    assert missing.status_code == 404


async def test_redo_endpoint(client):
    """POST sessions/{id}/redo resets the session and defers the worker."""
    from hermione.intelligence.service import complete_session, create_session

    s, _ = await create_session("ask", "redo via api")
    await complete_session(s.id, {"answer": "a", "citations": []}, "a")

    with patch(
        "hermione.api.routers.intelligence.run_intelligence_session.defer_async",
        new_callable=AsyncMock,
    ) as defer:
        resp = await client.post(f"/api/intelligence/sessions/{s.id}/redo")

    assert resp.status_code == 202
    assert resp.json()["status"] == "pending"
    defer.assert_awaited_once()


async def test_get_recent_includes_status(client):
    """GET recent returns ask/search sessions with their status."""
    from hermione.intelligence.service import create_session

    await create_session("ask", "recent question")
    resp = await client.get("/api/intelligence/recent")
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 1
    assert items[0]["status"] == "pending"
    assert items[0]["query"] == "recent question"


async def test_create_chat_conversation_endpoint(client):
    """Creating a chat conversation returns stored messages."""
    from hermione.chat.agent import ChatAgentResult

    with patch("hermione.chat.service.run_chat_turn", new_callable=AsyncMock) as run_chat_turn:
        run_chat_turn.return_value = ChatAgentResult(
            content="Because of embeddings.",
            citation_document_ids=[],
            tool_trace=[],
        )
        resp = await client.post(
            "/api/intelligence/chat/conversations",
            json={"message": "Why?"},
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["title"] == "Why?"
    assert len(body["messages"]) == 2
    assert body["messages"][1]["content"] == "Because of embeddings."


async def _read_sse_events(response):
    events: list[tuple[str, dict]] = []
    event_name: str | None = None
    data_lines: list[str] = []
    async for line in response.aiter_lines():
        if not line:
            if event_name is not None:
                events.append((event_name, json.loads("\n".join(data_lines))))
            event_name = None
            data_lines = []
            continue
        if line.startswith("event:"):
            event_name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_lines.append(line.split(":", 1)[1].strip())
    if event_name is not None:
        events.append((event_name, json.loads("\n".join(data_lines))))
    return events


async def test_create_chat_conversation_stream_endpoint(client):
    """Streaming create endpoint emits live events and stores the final message."""
    from hermione.chat.agent import ChatAgentResult, ChatAgentStreamUpdate

    async def fake_stream_chat_turn(*, conversation_id, messages, allow_thinking):
        assert conversation_id
        assert allow_thinking is True
        assert messages[-1].content == "Why stream?"
        yield ChatAgentStreamUpdate(kind="thinking_started")
        yield ChatAgentStreamUpdate(kind="thinking_delta", content="Checking notes.\n")
        yield ChatAgentStreamUpdate(
            kind="tool_call_started",
            tool_name="retrieve_context",
            tool_args={"query": "Why stream?", "limit": 8},
        )
        yield ChatAgentStreamUpdate(
            kind="tool_call_completed",
            tool_name="retrieve_context",
            tool_args={"query": "Why stream?", "limit": 8},
            returned_document_ids=[],
        )
        yield ChatAgentStreamUpdate(kind="assistant_delta", content="Streaming answer.")
        yield ChatAgentStreamUpdate(
            kind="completed",
            result=ChatAgentResult(
                content="Streaming answer.",
                citation_document_ids=[],
                tool_trace=[],
            ),
        )

    with patch("hermione.chat.service.stream_chat_turn", fake_stream_chat_turn):
        async with client.stream(
            "POST",
            "/api/intelligence/chat/conversations/stream",
            json={"message": "Why stream?"},
        ) as resp:
            events = await _read_sse_events(resp)

    assert resp.status_code == 200
    assert [name for name, _ in events] == [
        "message_started",
        "phase",
        "phase",
        "tool_call_started",
        "tool_call_completed",
        "assistant_delta",
        "phase",
        "message_completed",
    ]
    assert [data["phase"] for name, data in events if name == "phase"] == [
        "planning",
        "calling_tool",
        "finalizing",
    ]
    assert events[-1][1]["assistant_message"]["content"] == "Streaming answer."
    assert events[-1][1]["conversation"]["messages"][-1]["content"] == "Streaming answer."


async def test_submit_durable_chat_turn_returns_202_and_placeholder(client):
    """The durable endpoint returns immediately after enqueueing product state."""
    with patch(
        "hermione.api.routers.intelligence.enqueue_chat_turn",
        new_callable=AsyncMock,
    ) as enqueue:
        enqueue.return_value = 73
        resp = await client.post(
            "/api/intelligence/chat/turns",
            headers={"Idempotency-Key": str(_uuid.uuid4())},
            json={"message": "Run durably"},
        )

    assert resp.status_code == 202
    body = resp.json()
    assert body["turn"]["status"] == "queued"
    assert body["assistant_message"]["status"] == "pending"
    assert resp.headers["location"].endswith(body["turn"]["id"])
    enqueue.assert_awaited_once_with(body["turn"]["id"])


async def test_durable_chat_turn_surfaces_queue_outage_as_retryable_state(client):
    with patch(
        "hermione.api.routers.intelligence.enqueue_chat_turn",
        new_callable=AsyncMock,
        side_effect=ConnectionError("queue offline"),
    ):
        resp = await client.post(
            "/api/intelligence/chat/turns",
            headers={"Idempotency-Key": str(_uuid.uuid4())},
            json={"message": "Run when available"},
        )

    assert resp.status_code == 202
    assert resp.json()["turn"]["status"] == "failed"
    assert resp.json()["turn"]["error_code"] == "queue_unavailable"
    assert resp.json()["assistant_message"]["status"] == "failed"


async def test_durable_turn_event_endpoint_replays_to_terminal(client):
    """A disconnected observer can replay all stored events by sequence."""
    from hermione.chat.turns import claim_turn, complete_turn, create_turn

    submission = await create_turn(
        conversation_id=None,
        content="Replay me",
        idempotency_key=str(_uuid.uuid4()),
    )
    await claim_turn(submission.turn.id, job_id=1)
    await complete_turn(
        submission.turn.id,
        content="Replayed answer",
        citations=[],
        tool_trace=[],
    )

    async with client.stream(
        "GET",
        f"/api/intelligence/chat/turns/{submission.turn.id}/events",
    ) as resp:
        events = await _read_sse_events(resp)

    assert resp.status_code == 200
    assert [name for name, _ in events] == [
        "turn_queued",
        "turn_running",
        "message_completed",
    ]
    assert events[-1][1]["assistant_message"]["content"] == "Replayed answer"


async def test_get_chat_conversation_endpoint(client):
    """Stored chat conversations can be reloaded by id."""
    from hermione.chat.agent import ChatAgentResult
    from hermione.chat.service import create_conversation

    with patch("hermione.chat.service.run_chat_turn", new_callable=AsyncMock) as run_chat_turn:
        run_chat_turn.return_value = ChatAgentResult(
            content="Stored answer.",
            citation_document_ids=[],
            tool_trace=[],
        )
        conversation = await create_conversation("Reload me")

    resp = await client.get(f"/api/intelligence/chat/conversations/{conversation.id}")
    assert resp.status_code == 200
    assert resp.json()["id"] == str(conversation.id)
    assert len(resp.json()["messages"]) == 2


async def test_send_chat_message_endpoint(client):
    """Appending to a chat conversation returns the updated conversation."""
    from hermione.chat.agent import ChatAgentResult
    from hermione.chat.service import create_conversation

    with patch("hermione.chat.service.run_chat_turn", new_callable=AsyncMock) as run_chat_turn:
        run_chat_turn.side_effect = [
            ChatAgentResult(content="First answer.", citation_document_ids=[], tool_trace=[]),
            ChatAgentResult(content="Second answer.", citation_document_ids=[], tool_trace=[]),
        ]
        conversation = await create_conversation("First")
        resp = await client.post(
            f"/api/intelligence/chat/conversations/{conversation.id}/messages",
            json={"message": "Second"},
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["assistant_message"]["content"] == "Second answer."
    assert len(body["conversation"]["messages"]) == 4


async def test_send_chat_message_stream_endpoint_failure(client):
    """Streaming append endpoint emits a failed terminal event when the turn errors."""
    from hermione.chat.agent import ChatAgentResult
    from hermione.chat.service import create_conversation

    with patch("hermione.chat.service.run_chat_turn", new_callable=AsyncMock) as run_chat_turn:
        run_chat_turn.return_value = ChatAgentResult(
            content="First answer.",
            citation_document_ids=[],
            tool_trace=[],
        )
        conversation = await create_conversation("First")

    async def failing_stream_chat_turn(*, conversation_id, messages, allow_thinking):
        assert conversation_id == str(conversation.id)
        assert allow_thinking is True
        if False:
            yield None
        raise RuntimeError("provider offline")

    with patch("hermione.chat.service.stream_chat_turn", failing_stream_chat_turn):
        async with client.stream(
            "POST",
            f"/api/intelligence/chat/conversations/{conversation.id}/messages/stream",
            json={"message": "Second"},
        ) as resp:
            events = await _read_sse_events(resp)

    assert resp.status_code == 200
    assert [name for name, _ in events] == [
        "message_started",
        "phase",
        "phase",
        "message_failed",
    ]
    assert events[-1][1]["assistant_message"]["status"] == "failed"
    assert events[-1][1]["assistant_message"]["content"] == "Chat failed: provider offline"


async def test_retry_failed_chat_message_endpoint(client):
    """Retry replaces a failed assistant message in place."""
    from hermione.chat.agent import ChatAgentResult
    from hermione.chat.service import create_conversation

    with patch("hermione.chat.service.run_chat_turn", new_callable=AsyncMock) as run_chat_turn:
        run_chat_turn.side_effect = [
            RuntimeError("temporary outage"),
            ChatAgentResult(content="Recovered answer.", citation_document_ids=[], tool_trace=[]),
        ]
        conversation = await create_conversation("Retry me")
        failed_message = conversation.messages[-1]
        resp = await client.post(
            f"/api/intelligence/chat/conversations/{conversation.id}/messages/{failed_message.id}/retry"
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["assistant_message"]["id"] == str(failed_message.id)
    assert body["assistant_message"]["status"] == "ready"
    assert body["assistant_message"]["content"] == "Recovered answer."


async def test_recent_includes_chat_rows(client):
    """GET recent includes persisted chat conversations alongside sessions."""
    from hermione.chat.agent import ChatAgentResult
    from hermione.chat.service import create_conversation

    with patch("hermione.chat.service.run_chat_turn", new_callable=AsyncMock) as run_chat_turn:
        run_chat_turn.return_value = ChatAgentResult(
            content="Chat answer.",
            citation_document_ids=[],
            tool_trace=[],
        )
        await create_conversation("Recent chat")

    resp = await client.get("/api/intelligence/recent")
    assert resp.status_code == 200
    assert any(item["mode"] == "chat" and item["query"] == "Recent chat" for item in resp.json())


async def test_chat_wrapper_creates_durable_conversation(client):
    """Legacy POST /intelligence/chat now runs through durable chat storage."""
    from hermione.chat.agent import ChatAgentResult

    with patch("hermione.chat.service.run_chat_turn", new_callable=AsyncMock) as run_chat_turn:
        run_chat_turn.return_value = ChatAgentResult(
            content="Because of embeddings.",
            citation_document_ids=[],
            tool_trace=[],
        )
        resp = await client.post(
            "/api/intelligence/chat",
            json={"messages": [{"role": "user", "content": "Why?"}]},
        )

    assert resp.status_code == 200
    assert resp.json()["message"]["content"] == "Because of embeddings."

    async with async_session() as sess:
        rows = (await sess.execute(IntelligenceSession.__table__.select())).fetchall()
        chat_rows = (await sess.execute(ChatConversation.__table__.select())).fetchall()
    assert rows == []
    assert len(chat_rows) == 1


async def test_chat_no_user_message(client):
    """POST chat returns 422 when there is no user-role message."""
    resp = await client.post(
        "/api/intelligence/chat",
        json={"messages": [{"role": "assistant", "content": "Hello"}]},
    )
    assert resp.status_code == 422
