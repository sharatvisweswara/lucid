"""Tests for the Intelligence service, router, and DB model.

All DB-touching tests use the shared hermione_test database configured in
conftest.py. Endpoint tests use the ASGI test client pattern from test_api.py.
"""

import asyncio
import logging
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from hermione.api.app import app
from hermione.db import async_session
from hermione.models.knowledge import IntelligenceSession

# ---------------------------------------------------------------------------
# Phase 0 — model smoke test
# ---------------------------------------------------------------------------


def test_model_exists():
    """IntelligenceSession model is importable and has the expected table name."""
    assert IntelligenceSession.__tablename__ == "intelligence_sessions"
    col_names = {c.name for c in IntelligenceSession.__table__.columns}
    assert col_names >= {"id", "mode", "query", "preview", "created_at", "updated_at"}


# ---------------------------------------------------------------------------
# Phase 1 — service layer
# ---------------------------------------------------------------------------


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_record_session_insert():
    """record_session inserts a new row when the (mode, query) pair is new."""
    from hermione.intelligence.service import record_session

    await record_session("ask", "How does RRF work?", "Reciprocal Rank Fusion.")

    async with async_session() as sess:
        rows = (await sess.execute(IntelligenceSession.__table__.select())).fetchall()

    assert len(rows) == 1
    assert rows[0].mode == "ask"
    assert rows[0].query == "How does RRF work?"  # original casing preserved for display
    assert rows[0].preview == "Reciprocal Rank Fusion."


async def test_record_session_upsert():
    """Re-running the same (mode, query) updates preview + updated_at, not a new row."""
    from hermione.intelligence.service import record_session

    await record_session("ask", "same query", "first preview")
    await record_session("ask", "same query", "second preview")

    async with async_session() as sess:
        rows = (await sess.execute(IntelligenceSession.__table__.select())).fetchall()

    assert len(rows) == 1
    assert rows[0].preview == "second preview"


async def test_record_session_case_insensitive_dedup():
    """Queries that differ only in case dedupe to one row; latest casing wins."""
    from hermione.intelligence.service import record_session

    await record_session("search", "pgvector", "first")
    await record_session("search", "PGVECTOR", "second")

    async with async_session() as sess:
        rows = (await sess.execute(IntelligenceSession.__table__.select())).fetchall()

    assert len(rows) == 1
    assert rows[0].query == "PGVECTOR"  # most recent submission wins for display
    assert rows[0].preview == "second"


async def test_list_recent_ordering():
    """list_recent returns sessions ordered by updated_at DESC."""
    from hermione.intelligence.service import list_recent, record_session

    await record_session("ask", "first query", "p1")
    await record_session("search", "second query", "p2")
    await record_session("chat", "third query", "p3")

    rows = await list_recent(limit=20)

    # The last inserted row should be first (latest updated_at).
    assert rows[0].query == "third query"
    assert rows[-1].query == "first query"


async def test_list_recent_limit():
    """list_recent respects the limit parameter."""
    from hermione.intelligence.service import record_session, list_recent

    for i in range(5):
        await record_session("ask", f"query {i}", f"preview {i}")

    rows = await list_recent(limit=3)
    assert len(rows) == 3


async def test_record_session_db_error(caplog):
    """record_session swallows DB errors and logs a WARNING — never raises."""
    from hermione.intelligence import service as svc

    original = svc.async_session

    class _FailSession:
        async def __aenter__(self):
            raise Exception("DB connection refused")

        async def __aexit__(self, *_):
            pass

    svc.async_session = lambda: _FailSession()
    try:
        with caplog.at_level(logging.WARNING, logger="hermione.intelligence.service"):
            # Must NOT raise.
            await svc.record_session("ask", "any query", "any preview")

        assert any("DB" in r.message or "record_session" in r.message or "connection" in r.message.lower() for r in caplog.records), \
            f"Expected a WARNING log, got: {[r.message for r in caplog.records]}"
    finally:
        svc.async_session = original


@pytest.mark.parametrize(
    "text,expected",
    [
        ("", ""),
        ("   ", ""),
        ("Hello world.", "Hello world."),
        ("First sentence. Second sentence.", "First sentence."),
        ("A" * 200, "A" * 120),  # No sentence boundary — truncated to 120
        (". starts with period", ". starts with period"),  # degenerate leading period
    ],
)
def test_first_sentence(text, expected):
    """first_sentence handles degenerate and normal inputs."""
    from hermione.intelligence.service import first_sentence

    result = first_sentence(text)
    assert result == expected, f"got {result!r} for input {text!r}"


# ---------------------------------------------------------------------------
# Phase 2 — API endpoints
# ---------------------------------------------------------------------------


async def test_get_recent_empty(client):
    """GET /api/intelligence/recent returns [] when no sessions exist."""
    resp = await client.get("/api/intelligence/recent")
    assert resp.status_code == 200
    assert resp.json() == []


async def test_get_recent_returns_sessions(client):
    """GET /api/intelligence/recent returns persisted sessions."""
    from hermione.intelligence.service import record_session

    await record_session("ask", "test question", "A preview sentence.")

    resp = await client.get("/api/intelligence/recent")
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 1
    assert items[0]["mode"] == "ask"
    assert items[0]["query"] == "test question"
    assert items[0]["preview"] == "A preview sentence."
    assert "id" in items[0]
    assert "updated_at" in items[0]


async def test_post_chat_returns_message(client):
    """POST /api/intelligence/chat returns a message with role=assistant."""
    with patch("hermione.api.routers.intelligence.answer") as mock_answer:
        from hermione.query.service import AnswerResult
        mock_answer.return_value = AnswerResult(
            text="Because of how embeddings work.",
            sources=[],
        )
        resp = await client.post(
            "/api/intelligence/chat",
            json={"messages": [{"role": "user", "content": "Why embeddings?"}]},
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["message"]["role"] == "assistant"
    assert body["message"]["content"] == "Because of how embeddings work."
    assert isinstance(body["message"]["citations"], list)


async def test_post_chat_persists_result(client):
    """POST /api/intelligence/chat stores the full exchange so it can be restored."""
    import uuid as _uuid

    doc_id = _uuid.uuid4()
    with patch("hermione.api.routers.intelligence.answer") as mock_answer:
        from hermione.query.service import AnswerResult, DocumentSource

        mock_answer.return_value = AnswerResult(
            text="Embeddings capture meaning. They power retrieval.",
            sources=[DocumentSource(document_id=doc_id, title="Embeddings 101", summary="Vectors.")],
        )
        resp = await client.post(
            "/api/intelligence/chat",
            json={"messages": [{"role": "user", "content": "Why embeddings?"}]},
        )

    assert resp.status_code == 200

    async with async_session() as sess:
        rows = (
            await sess.execute(
                IntelligenceSession.__table__.select().where(
                    IntelligenceSession.__table__.c.mode == "chat"
                )
            )
        ).fetchall()

    assert len(rows) == 1
    result = rows[0].result
    assert result["content"] == "Embeddings capture meaning. They power retrieval."
    assert result["citations"][0]["document_id"] == str(doc_id)
    assert result["citations"][0]["title"] == "Embeddings 101"


async def test_post_chat_empty_messages(client):
    """POST /api/intelligence/chat returns 422 when messages list is empty."""
    resp = await client.post("/api/intelligence/chat", json={"messages": []})
    assert resp.status_code == 422


async def test_post_chat_no_user_message(client):
    """POST /api/intelligence/chat returns 422 when no role=user message exists."""
    resp = await client.post(
        "/api/intelligence/chat",
        json={"messages": [{"role": "assistant", "content": "Hello"}]},
    )
    assert resp.status_code == 422


async def test_answer_records_session(client):
    """POST /api/answer records an ask session before responding."""
    with (
        patch("hermione.api.routers.query._search", new_callable=AsyncMock),
        patch("hermione.api.routers.query._answer", new_callable=AsyncMock) as mock_answer,
    ):
        from hermione.query.service import AnswerResult
        mock_answer.return_value = AnswerResult(
            text="Answer text here. More detail follows.",
            sources=[],
        )
        resp = await client.post(
            "/api/answer", json={"question": "What is pgvector?"}
        )
        # Yield to the event loop so BackgroundTask callbacks run.
        await asyncio.sleep(0)

    assert resp.status_code == 200

    async with async_session() as sess:
        rows = (
            await sess.execute(
                IntelligenceSession.__table__.select().where(
                    IntelligenceSession.__table__.c.mode == "ask"
                )
            )
        ).fetchall()

    assert len(rows) == 1
    assert rows[0].query == "What is pgvector?"


async def test_search_records_session(client):
    """POST /api/search records a search session before responding."""
    with patch("hermione.api.routers.query._search", new_callable=AsyncMock) as mock_search:
        mock_search.return_value = []
        resp = await client.post(
            "/api/search", json={"query": "hybrid retrieval"}
        )
        await asyncio.sleep(0)

    assert resp.status_code == 200

    async with async_session() as sess:
        rows = (
            await sess.execute(
                IntelligenceSession.__table__.select().where(
                    IntelligenceSession.__table__.c.mode == "search"
                )
            )
        ).fetchall()

    assert len(rows) == 1
    assert rows[0].query == "hybrid retrieval"
