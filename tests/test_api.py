"""Smoke tests for the FastAPI HTTP layer — one per route group.

Uses httpx's ASGITransport (the async-native equivalent of FastAPI's TestClient)
so requests run on the same event loop as the patched test-DB session factory.
"""

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event

import lucid.db as db_mod
from lucid.api.app import app
from lucid.db import async_session
from lucid.models.knowledge import (
    Chunk,
    Document,
    DocumentEntity,
    DocumentStatus,
    EmailMessageLocation,
    EncryptedSecret,
    Entity,
    Source,
    Stream,
    StreamKind,
    StreamMode,
    StreamTriageLedger,
    TriageDisposition,
)


@pytest.fixture(autouse=True)
def _stub_source_validation(monkeypatch):
    # These API fixture hosts are deliberately fictional. Setup validation itself
    # has dedicated provider doubles in test_source_setup.py.
    monkeypatch.setattr("lucid.streams.setup.validate_source", AsyncMock(return_value=None))


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
def _mock_ai():
    with patch(
        "lucid.ingest.service.embed_texts", side_effect=lambda texts: [[0.1] * 768 for _ in texts]
    ):
        yield


async def _seed_source(name: str) -> int:
    async with async_session() as session:
        existing = await session.execute(Source.__table__.select().where(Source.name == name))
        row = existing.first()
        if row:
            return row.id
        src = Source(name=name)
        session.add(src)
        await session.commit()
        await session.refresh(src)
        return src.id


async def _seed_document(
    *,
    title: str = "Doc",
    source_name: str = "note",
    status: DocumentStatus = DocumentStatus.ready,
    stream_id: uuid.UUID | None = None,
    external_id: str | None = None,
    error_message: str | None = None,
) -> uuid.UUID:
    source_id = await _seed_source(source_name)
    async with async_session() as session:
        doc = Document(
            title=title,
            content_type="text/x-note",
            normalized_content="hello world",
            source_id=source_id,
            status=status,
            stream_id=stream_id,
            external_id=external_id,
            error_message=error_message,
            source_meta={"from": "alice@example.com"},
        )
        session.add(doc)
        await session.commit()
        await session.refresh(doc)
        return doc.id


async def _set_document_dates(
    document_id: uuid.UUID, *, created_at: datetime, updated_at: datetime
) -> None:
    async with async_session() as session:
        doc = await session.get(Document, document_id)
        assert doc is not None
        doc.created_at = created_at
        doc.updated_at = updated_at
        await session.commit()


# --- capabilities ------------------------------------------------------------


async def test_capabilities(client):
    resp = await client.get("/api/capabilities")
    assert resp.status_code == 200
    body = resp.json()
    assert body == {
        "triage": True,
        "handled_state": True,
        "dev_streams": True,
        "graph_viz": False,
        "associations": False,
    }


async def test_bootstrap(client):
    resp = await client.get("/api/bootstrap")
    assert resp.status_code == 200
    body = resp.json()
    assert body["product_name"] == "Lucid"
    assert body["capabilities"]["dev_streams"] is True
    assert body["supported_stream_kinds"] == [
        "rss",
        "email",
        "github",
        "jira",
        "slack",
        "privacy",
        "plaid",
    ]


async def test_slack_oauth_start_requires_local_client_configuration(client, monkeypatch):
    from lucid.config import settings

    monkeypatch.setattr(settings, "slack_oauth_client_id", "")
    monkeypatch.setattr(settings, "slack_oauth_client_secret", "")
    response = await client.post("/api/streams/slack/oauth/start")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "slack_oauth_unconfigured"


# --- streams -----------------------------------------------------------------


async def test_streams_crud_and_secret_backed_connectors(client, monkeypatch):
    # empty list
    resp = await client.get("/api/streams")
    assert resp.status_code == 200
    assert resp.json() == []

    # create — rss defaults to inbox mode
    resp = await client.post(
        "/api/streams",
        json={"kind": "rss", "url": "https://example.com/feed.xml", "title": "Example"},
    )
    assert resp.status_code == 200, resp.text
    stream = resp.json()
    assert stream["kind"] == "rss"
    assert stream["mode"] == "inbox"
    assert stream["enabled"] is True
    assert "last_success_at" in stream
    assert "created_at" in stream
    stream_id = stream["id"]

    # generic create still rejects secret-backed kinds
    resp = await client.post(
        "/api/streams",
        json={"kind": "email", "url": "imap://mail", "config": {"password": "hunter2"}},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "unsupported_stream_kind"

    monkeypatch.setenv("LUCID_ENCRYPTION_KEY", "r7gp2N-4eaDeTHgrkh4KvQaM2MQv5c0A6A5jDFR5wJ0=")

    secret_backed_requests = {
        "/api/streams/email": {
            "host": "imap.example.com",
            "username": "ada@example.com",
            "password": "secret",
        },
        "/api/streams/github": {
            "owner_repo": "acme/lucid",
            "token": "secret",
        },
        "/api/streams/jira": {
            "site_url": "https://jira.example.com",
            "project": "ENG",
            "email": "ada@example.com",
            "token": "secret",
        },
    }
    created_secret_ids: list[uuid.UUID] = []
    for path, body in secret_backed_requests.items():
        resp = await client.post(path, json=body)
        assert resp.status_code == 200, resp.text
        created = resp.json()
        assert created["kind"] in {"email", "github", "jira"}
        async with async_session() as session:
            row = await session.get(Stream, uuid.UUID(created["id"]))
            assert row is not None
            assert row.secret_id is not None
            created_secret_ids.append(row.secret_id)

    async with async_session() as session:
        for secret_id in created_secret_ids:
            secret = await session.get(EncryptedSecret, secret_id)
            assert secret is not None
            assert secret.ciphertext != "secret"

    # patch: disable + change interval
    resp = await client.patch(
        f"/api/streams/{stream_id}", json={"enabled": False, "poll_interval_seconds": 120}
    )
    assert resp.status_code == 200
    assert resp.json()["enabled"] is False
    assert resp.json()["poll_interval_seconds"] == 120

    await client.patch(f"/api/streams/{stream_id}", json={"enabled": True})

    # poll (mock the actual network poll) — response is now a StreamModel
    with patch("lucid.api.routers.streams.poll_rss_stream", new_callable=AsyncMock) as poll:
        resp = await client.post(f"/api/streams/{stream_id}/poll")
        assert resp.status_code == 200
        poll.assert_awaited_once()
        polled_stream = resp.json()
        assert polled_stream["id"] == stream_id

    resp = await client.post(f"/api/streams/{stream_id}/reset-cursor")
    assert resp.status_code == 200
    assert resp.json() == {"cursor_reset": True}

    # delete
    resp = await client.delete(f"/api/streams/{stream_id}")
    assert resp.status_code == 200


async def test_rss_stream_create_resolves_feed_title(client):
    fake_title = "Netflix TechBlog - Medium"
    with patch(
        "lucid.streams.setup.validate_source",
        new=AsyncMock(return_value=fake_title),
    ) as mock_resolve:
        resp = await client.post(
            "/api/streams",
            json={"kind": "rss", "url": "https://netflixtechblog.com/feed"},
        )

    assert resp.status_code == 200, resp.text
    stream = resp.json()
    assert stream["title"] == fake_title
    mock_resolve.assert_awaited_once_with(
        StreamKind.rss,
        "https://netflixtechblog.com/feed",
        {},
        None,
    )


async def test_stream_not_found(client):
    resp = await client.patch(f"/api/streams/{uuid.uuid4()}", json={"enabled": True})
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"
    # an invalid UUID on a real route → 400 JSON error envelope
    resp = await client.patch("/api/streams/not-a-uuid", json={"enabled": True})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_uuid"


async def test_email_capture_api_is_strict_secret_safe_and_reports_grouped_status(
    client, monkeypatch
):
    """Email capture has a narrow, privacy-safe API surface for setup and edits."""
    monkeypatch.setenv("LUCID_ENCRYPTION_KEY", "r7gp2N-4eaDeTHgrkh4KvQaM2MQv5c0A6A5jDFR5wJ0=")

    created = await client.post(
        "/api/streams/email",
        json={
            "host": "imap.example.com",
            "username": "ada@example.com",
            "password": "never-return-this",
            "mailboxes": "INBOX, Knowledge",
        },
    )
    assert created.status_code == 200, created.text
    email = created.json()
    assert email["config"]["email_capture"] == {
        "strategy": "starred",
        "initial_backfill_count": 20,
    }
    assert email["capture_status"] == {
        "strategy": "starred",
        "label": "Starred / Flagged",
        "skipped_count": 0,
        "pending_count": 0,
        "oldest_skipped_checked_at": None,
        "most_recent_signal_matched_at": None,
    }
    assert "never-return-this" not in created.text
    assert "ciphertext" not in created.text
    assert "secret_id" not in created.text

    stream_id = uuid.UUID(email["id"])
    async with async_session() as session:
        stream = await session.get(Stream, stream_id)
        assert stream is not None
        stream.config = {
            **(stream.config or {}),
            "password": "also-never-return-this",
            "secret_id": "secret-row-id",
            "nested": {"ciphertext": "encrypted-value"},
        }
        skipped = StreamTriageLedger(
            stream_id=stream_id,
            external_id="skipped-message",
            disposition=TriageDisposition.skipped,
            decided_by_rule="\\Flagged",
            policy_version="v1",
            last_signal_checked_at=datetime(2026, 8, 1, tzinfo=UTC),
        )
        session.add(skipped)
        session.add(
            StreamTriageLedger(
                stream_id=stream_id,
                external_id="pending-message",
                disposition=TriageDisposition.pending,
                decided_by_rule="\\Flagged",
                policy_version="v1",
                signal_matched_at=datetime(2026, 8, 2, tzinfo=UTC),
            )
        )
        await session.flush()
        session.add(
            EmailMessageLocation(
                ledger_id=skipped.id,
                stream_id=stream_id,
                mailbox="INBOX",
                uidvalidity=1,
                uid=1,
            )
        )
        await session.commit()

    listed = await client.get("/api/streams")
    assert listed.status_code == 200
    listed_email = next(item for item in listed.json() if item["id"] == str(stream_id))
    assert "also-never-return-this" not in str(listed_email)
    assert "secret-row-id" not in str(listed_email)
    assert "encrypted-value" not in str(listed_email)
    assert listed_email["capture_status"] == {
        "strategy": "starred",
        "label": "Starred / Flagged",
        "skipped_count": 1,
        "pending_count": 1,
        "oldest_skipped_checked_at": "2026-08-01T00:00:00Z",
        "most_recent_signal_matched_at": "2026-08-02T00:00:00Z",
    }

    changed = await client.patch(
        f"/api/streams/{stream_id}/email-capture", json={"strategy": "all"}
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["capture_status"]["strategy"] == "all"
    assert changed.json()["capture_status"]["label"] == "Capture all mail"
    assert changed.json()["capture_status"]["skipped_count"] == 0
    assert changed.json()["capture_status"]["pending_count"] == 2
    assert changed.json()["capture_status"]["most_recent_signal_matched_at"] == (
        "2026-08-02T00:00:00Z"
    )

    generic_capture_patch = await client.patch(
        f"/api/streams/{stream_id}", json={"email_capture": {"strategy": "starred"}}
    )
    assert generic_capture_patch.status_code == 422

    invalid_strategy = await client.patch(
        f"/api/streams/{stream_id}/email-capture", json={"strategy": "labels"}
    )
    assert invalid_strategy.status_code == 422
    invalid_extra = await client.patch(
        f"/api/streams/{stream_id}/email-capture", json={"strategy": "starred", "color": "red"}
    )
    assert invalid_extra.status_code == 422
    leaked_credential = await client.patch(
        f"/api/streams/{stream_id}/email-capture",
        json={"strategy": "starred", "password": "must-not-be-accepted"},
    )
    assert leaked_credential.status_code == 422

    rss_id = await _seed_stream(kind=StreamKind.rss)
    non_email = await client.patch(
        f"/api/streams/{rss_id}/email-capture", json={"strategy": "all"}
    )
    assert non_email.status_code == 400
    assert non_email.json()["error"]["code"] == "not_email_stream"


async def test_email_capture_strategy_patch_preserves_omitted_backfill_count(client, monkeypatch):
    monkeypatch.setenv("LUCID_ENCRYPTION_KEY", "r7gp2N-4eaDeTHgrkh4KvQaM2MQv5c0A6A5jDFR5wJ0=")
    created = await client.post(
        "/api/streams/email",
        json={
            "host": "imap.example.com",
            "username": "ada@example.com",
            "password": "secret",
            "email_capture": {"strategy": "starred", "initial_backfill_count": 47},
        },
    )
    assert created.status_code == 200, created.text

    changed = await client.patch(
        f"/api/streams/{created.json()['id']}/email-capture",
        json={"strategy": "all"},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["config"]["email_capture"] == {
        "strategy": "all",
        "initial_backfill_count": 47,
    }

    changed_again = await client.patch(
        f"/api/streams/{created.json()['id']}/email-capture",
        json={"strategy": "starred", "initial_backfill_count": 31},
    )
    assert changed_again.status_code == 200, changed_again.text
    assert changed_again.json()["config"]["email_capture"] == {
        "strategy": "starred",
        "initial_backfill_count": 31,
    }


async def test_stream_list_groups_capture_and_queue_status_in_three_queries(client):
    async with async_session() as session:
        session.add_all(
            [
                Stream(
                    kind=StreamKind.email,
                    mode=StreamMode.capture,
                    url=f"imap://{index}.example.com",
                    config={"host": f"{index}.example.com"},
                )
                for index in range(3)
            ]
            + [
                Stream(
                    kind=StreamKind.rss,
                    mode=StreamMode.inbox,
                    url=f"https://{index}.example.com/feed",
                )
                for index in range(2)
            ]
        )
        await session.commit()

    statements: list[str] = []

    def record_statement(_conn, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().casefold().startswith("select"):
            statements.append(statement)

    event.listen(db_mod.engine.sync_engine, "before_cursor_execute", record_statement)
    try:
        response = await client.get("/api/streams")
    finally:
        event.remove(db_mod.engine.sync_engine, "before_cursor_execute", record_statement)

    assert response.status_code == 200, response.text
    assert len(response.json()) == 5
    assert all(
        stream["capture_status"]["strategy"] == "starred"
        for stream in response.json()
        if stream["kind"] == "email"
    )
    assert len(statements) == 3
    assert sum("stream_triage_ledger" in statement for statement in statements) == 1


async def test_email_capture_create_rejects_invalid_mailboxes_and_unknown_config(
    client, monkeypatch
):
    monkeypatch.setenv("LUCID_ENCRYPTION_KEY", "r7gp2N-4eaDeTHgrkh4KvQaM2MQv5c0A6A5jDFR5wJ0=")
    base = {
        "host": "imap.example.com",
        "username": "ada@example.com",
        "password": "secret",
    }
    invalid_mailbox = await client.post(
        "/api/streams/email", json={**base, "mailboxes": "INBOX\nBcc"}
    )
    assert invalid_mailbox.status_code == 422
    invalid_capture = await client.post(
        "/api/streams/email",
        json={**base, "email_capture": {"strategy": "all", "folder": "Archive"}},
    )
    assert invalid_capture.status_code == 422


# --- library + documents -----------------------------------------------------


async def test_library_and_document_detail(client):
    doc_id = await _seed_document(title="Hello", source_name="note")

    resp = await client.get("/api/library")
    assert resp.status_code == 200
    body = resp.json()
    # Library now returns { items: [...], cursor: null }
    assert body["cursor"] is None
    rows = body["items"]
    assert len(rows) == 1
    assert rows[0]["title"] == "Hello"
    assert rows[0]["source_name"] == "note"
    assert rows[0]["id"] == str(doc_id)

    # filter by source_type that matches nothing
    resp = await client.get("/api/library", params={"source_type": "url"})
    assert resp.json()["items"] == []

    # empty-string filters mean "no filter", not "match the empty string"
    resp = await client.get("/api/library", params={"source_type": "", "status": ""})
    assert resp.status_code == 200
    assert len(resp.json()["items"]) == 1

    # detail — Document shape with id, source_name, summary as object or null
    resp = await client.get(f"/api/documents/{doc_id}")
    assert resp.status_code == 200
    detail = resp.json()
    assert detail["title"] == "Hello"
    assert detail["status"] == "ready"
    assert detail["source_name"] == "note"
    assert detail["id"] == str(doc_id)
    # summary is null when no summary row exists
    assert detail["summary"] is None

    # entities + links (empty)
    assert (await client.get(f"/api/documents/{doc_id}/entities")).json() == []
    assert (await client.get(f"/api/documents/{doc_id}/links")).json() == []

    # delete
    resp = await client.delete(f"/api/documents/{doc_id}")
    assert resp.status_code == 200
    assert (await client.get(f"/api/documents/{doc_id}")).status_code == 404


async def test_library_stream_filters(client):
    stream_id = await _seed_stream(kind=StreamKind.rss, mode=StreamMode.inbox)
    stream_doc_id = await _seed_document(
        title="Stream document",
        source_name="rss",
        stream_id=stream_id,
        external_id="rss-1",
    )
    manual_doc_id = await _seed_document(title="Manual document", source_name="note")

    resp = await client.get("/api/library", params={"stream_id": str(stream_id)})
    assert resp.status_code == 200, resp.text
    rows = resp.json()["items"]
    assert [row["id"] for row in rows] == [str(stream_doc_id)]
    assert rows[0]["stream_id"] == str(stream_id)
    assert rows[0]["stream_kind"] == "rss"

    resp = await client.get("/api/library", params={"stream_kind": "rss"})
    assert resp.status_code == 200, resp.text
    assert [row["id"] for row in resp.json()["items"]] == [str(stream_doc_id)]

    resp = await client.get("/api/library", params={"origin": "stream"})
    assert resp.status_code == 200, resp.text
    assert [row["id"] for row in resp.json()["items"]] == [str(stream_doc_id)]

    resp = await client.get("/api/library", params={"origin": "manual"})
    assert resp.status_code == 200, resp.text
    assert [row["id"] for row in resp.json()["items"]] == [str(manual_doc_id)]


@pytest.mark.parametrize(
    ("sort", "order"),
    [
        ("created_at", "asc"),
        ("created_at", "desc"),
        ("updated_at", "asc"),
        ("updated_at", "desc"),
        ("source", "asc"),
        ("source", "desc"),
    ],
)
async def test_library_sorting_uses_stable_composite_cursors(client, sort, order):
    document_ids = [
        await _seed_document(title=f"Equal time {index}", source_name="note") for index in range(4)
    ]
    equal_time = datetime(2026, 6, 1, 12, tzinfo=UTC)
    for document_id in document_ids:
        await _set_document_dates(document_id, created_at=equal_time, updated_at=equal_time)

    first = await client.get("/api/library", params={"sort": sort, "order": order, "limit": 2})
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert first_body["cursor"]

    second = await client.get(
        "/api/library",
        params={
            "sort": sort,
            "order": order,
            "limit": 2,
            "cursor": first_body["cursor"],
        },
    )
    assert second.status_code == 200, second.text

    first_ids = [row["id"] for row in first_body["items"]]
    second_ids = [row["id"] for row in second.json()["items"]]
    assert set(first_ids).isdisjoint(second_ids)
    assert first_ids + second_ids == sorted(first_ids + second_ids, reverse=order == "desc")
    assert set(first_ids + second_ids) == {str(document_id) for document_id in document_ids}


async def test_library_sorts_by_updated_at_and_source(client):
    old_note = await _seed_document(title="Old note", source_name="note")
    current_email = await _seed_document(title="Current email", source_name="email")
    new_url = await _seed_document(title="New URL", source_name="url")
    await _set_document_dates(
        old_note,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        updated_at=datetime(2026, 1, 2, tzinfo=UTC),
    )
    await _set_document_dates(
        current_email,
        created_at=datetime(2026, 1, 2, tzinfo=UTC),
        updated_at=datetime(2026, 1, 3, tzinfo=UTC),
    )
    await _set_document_dates(
        new_url,
        created_at=datetime(2026, 1, 3, tzinfo=UTC),
        updated_at=datetime(2026, 1, 4, tzinfo=UTC),
    )

    updated = await client.get("/api/library", params={"sort": "updated_at", "order": "asc"})
    assert updated.status_code == 200, updated.text
    assert [row["title"] for row in updated.json()["items"]] == [
        "Old note",
        "Current email",
        "New URL",
    ]

    source = await client.get("/api/library", params={"sort": "source", "order": "desc"})
    assert source.status_code == 200, source.text
    assert [row["source_name"] for row in source.json()["items"]] == ["url", "note", "email"]


async def test_library_rejects_invalid_sort_values(client):
    bad_sort = await client.get("/api/library", params={"sort": "title"})
    assert bad_sort.status_code == 400
    assert bad_sort.json()["error"]["code"] == "invalid_sort"

    bad_order = await client.get("/api/library", params={"order": "sideways"})
    assert bad_order.status_code == 400
    assert bad_order.json()["error"]["code"] == "invalid_order"


async def test_document_detail_not_found(client):
    resp = await client.get(f"/api/documents/{uuid.uuid4()}")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


async def test_reprocess_document(client):
    doc_id = await _seed_document(
        title="Reprocess me",
        source_name="note",
        status=DocumentStatus.failed,
        error_message="boom",
    )
    with patch("lucid.api.routers.documents.reprocess_document_by_id") as mock_task:
        mock_task.defer_async = AsyncMock()
        resp = await client.post(f"/api/documents/{doc_id}/reprocess")
    assert resp.status_code == 202, resp.text
    assert resp.json()["status"] == "pending"
    assert resp.json()["error_message"] is None
    assert resp.json()["source_name"] == "note"
    mock_task.defer_async.assert_awaited_once_with(document_id=str(doc_id))


@pytest.mark.usefixtures("_mock_ai")
async def test_reprocess_failed_understanding_reuses_capture(client, finish_understanding):
    from tests.test_understanding import RuntimeDouble

    result = await client.post("/api/ingest/note", json={"text": "Short fixture note"})
    identifier = result.json()["id"]
    doc_id = uuid.UUID(identifier)
    runtime = RuntimeDouble()
    runtime.entity_candidates = AsyncMock(side_effect=TimeoutError())
    assert await finish_understanding(doc_id, runtime) == DocumentStatus.failed
    async with async_session() as session:
        initial_generation = (await session.get(Document, doc_id)).evidence_generation
    with patch("lucid.api.routers.documents.reprocess_document_by_id.defer_async") as recapture:
        retry = await client.post(f"/api/documents/{identifier}/reprocess")
        assert retry.status_code == 202, retry.text
        assert retry.json()["processing_stage"] == "understanding"
        recapture.assert_not_called()
    assert await finish_understanding(doc_id) == DocumentStatus.ready
    async with async_session() as session:
        assert (await session.get(Document, doc_id)).evidence_generation == initial_generation


async def test_reprocess_document_not_found(client):
    resp = await client.post(f"/api/documents/{uuid.uuid4()}/reprocess")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


async def test_reprocess_document_rejects_non_failed(client):
    doc_id = await _seed_document(
        title="Ready doc",
        source_name="note",
        status=DocumentStatus.ready,
    )
    with patch("lucid.api.routers.documents.reprocess_document_by_id") as mock_task:
        mock_task.defer_async = AsyncMock()
        resp = await client.post(f"/api/documents/{doc_id}/reprocess")
    assert resp.status_code == 409, resp.text
    assert resp.json()["error"]["code"] == "not_failed"
    mock_task.defer_async.assert_not_awaited()


async def test_library_surfaces_failed_error_message(client):
    doc_id = await _seed_document(
        title="Broken upload",
        source_name="note",
        status=DocumentStatus.failed,
        error_message="Docling conversion failed",
    )
    resp = await client.get("/api/library", params={"status": "failed"})
    assert resp.status_code == 200, resp.text
    rows = resp.json()["items"]
    assert [row["id"] for row in rows] == [str(doc_id)]
    assert rows[0]["error_message"] == "Docling conversion failed"


# --- search + answer ---------------------------------------------------------


async def test_search_and_answer(client):
    with patch("lucid.query.service.embed_query", new_callable=AsyncMock) as embed:
        embed.return_value = [0.1] * 768
        resp = await client.post("/api/search", json={"query": "anything"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["results"] == []
        assert body["total_count"] == 0
        assert body["limit"] == 10
        assert body["offset"] == 0
        assert isinstance(body["search_latency_ms"], int)

        resp = await client.post("/api/answer", json={"question": "anything?"})
        assert resp.status_code == 200
        body = resp.json()
        assert "answer" in body
        assert body["citations"] == []


# --- entities ----------------------------------------------------------------


async def test_entities(client):
    # two entities co-occurring in one document
    doc_id = await _seed_document(title="Entity doc")
    async with async_session() as session:
        e1 = Entity(name="Alice", entity_type="person")
        e2 = Entity(name="Acme", entity_type="organization")
        session.add_all([e1, e2])
        await session.flush()
        session.add_all(
            [
                DocumentEntity(document_id=doc_id, entity_id=e1.id, mention_count=3),
                DocumentEntity(document_id=doc_id, entity_id=e2.id, mention_count=1),
            ]
        )
        await session.commit()
        e1_id = e1.id

    # /api/entities returns groups by type; Alice (person) + Acme (organization) → 2 groups
    resp = await client.get("/api/entities")
    assert resp.status_code == 200
    groups = resp.json()
    assert len(groups) == 2
    names = {e["name"] for g in groups for e in g["entities"]}
    assert names == {"Alice", "Acme"}

    resp = await client.get("/api/entities", params={"query": "Ali"})
    assert [e["name"] for g in resp.json() for e in g["entities"]] == ["Alice"]

    limited = await client.get("/api/entities", params={"limit": 1})
    assert limited.status_code == 200
    assert sum(len(group["entities"]) for group in limited.json()) == 1

    resp = await client.get(f"/api/entities/{e1_id}")
    assert resp.status_code == 200
    detail = resp.json()
    assert detail["entity"]["name"] == "Alice"
    assert len(detail["documents"]) == 1
    # connected_entities is grouped by type as well
    connected = [e for g in detail["connected_entities"] for e in g["entities"]]
    assert [c["name"] for c in connected] == ["Acme"]
    # ConnectedEntity now uses shared_document_count (was co_occurrence_count)
    assert connected[0]["shared_document_count"] == 1

    assert (await client.get("/api/entities/999999")).status_code == 404


async def test_entity_curation_routes_resolve_aliases_and_retired_ids(client):
    document_id = await _seed_document(title="Merged entity document")
    async with async_session() as session:
        source = Entity(name="Open AI", entity_type="organization")
        target = Entity(name="OpenAI", entity_type="organization")
        other = Entity(name="Other organization", entity_type="organization")
        session.add_all([source, target, other])
        await session.flush()
        session.add(DocumentEntity(document_id=document_id, entity_id=source.id, mention_count=2))
        await session.commit()
        source_id, target_id, other_id = source.id, target.id, other.id

    added = await client.post(
        f"/api/entities/{target_id}/aliases",
        json={"name": "OpenAI Labs"},
    )
    assert added.status_code == 200, added.text
    added_body = added.json()
    assert added_body["operation"] == "alias_added"
    assert added_body["entity"]["entity_id"] == target_id
    assert added_body["alias"]["name"] == "OpenAI Labs"
    alias_id = added_body["alias"]["alias_id"]

    matches = await client.get("/api/entities", params={"query": "Labs"})
    assert matches.status_code == 200
    assert [entity["entity_id"] for group in matches.json() for entity in group["entities"]] == [
        target_id
    ]

    merged = await client.post(
        f"/api/entities/{source_id}/merge",
        json={"target_entity_id": target_id},
        headers={"Idempotency-Key": "api-entity-merge"},
    )
    assert merged.status_code == 200, merged.text
    assert merged.json() == {
        "operation": "merge",
        "entity": {
            "entity_id": target_id,
            "name": "OpenAI",
            "entity_type": "organization",
            "description": None,
            "document_count": 1,
            "identity_scope": "global",
        },
        "alias": None,
        "source_entity_id": source_id,
        "affected_document_count": 1,
        "idempotent": False,
    }

    detail = await client.get(f"/api/entities/{source_id}")
    assert detail.status_code == 200
    assert detail.json()["entity"]["entity_id"] == target_id
    assert detail.json()["resolved_from_entity_id"] == source_id
    assert {alias["name"] for alias in detail.json()["aliases"]} == {"Open AI", "OpenAI Labs"}
    assert [event["operation"] for event in detail.json()["curation_events"]] == [
        "alias_added",
        "merge",
    ]

    retired_name_matches = await client.get("/api/entities", params={"query": "Open AI"})
    assert retired_name_matches.status_code == 200
    assert [
        entity["entity_id"]
        for group in retired_name_matches.json()
        for entity in group["entities"]
    ] == [target_id]

    replay = await client.post(
        f"/api/entities/{source_id}/merge",
        json={"target_entity_id": target_id},
        headers={"Idempotency-Key": "api-entity-merge"},
    )
    assert replay.status_code == 200
    assert replay.json()["idempotent"] is True

    conflict = await client.post(
        f"/api/entities/{source_id}/merge",
        json={"target_entity_id": other_id},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "merge_conflict"

    removed = await client.delete(f"/api/entities/{target_id}/aliases/{alias_id}")
    assert removed.status_code == 200
    assert removed.json()["operation"] == "alias_removed"
    assert removed.json()["alias"]["alias_id"] == alias_id


async def test_entity_curation_routes_map_stable_errors(client):
    missing = await client.post("/api/entities/999999/aliases", json={"name": "OpenAI"})
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "entity_not_found"

    document_id = await _seed_document(title="Curation errors")
    async with async_session() as session:
        first = Entity(name="First", entity_type="organization")
        second = Entity(name="Second", entity_type="organization")
        third = Entity(name="Third", entity_type="organization")
        person = Entity(name="Person", entity_type="person")
        session.add_all([first, second, third, person])
        await session.flush()
        session.add(DocumentEntity(document_id=document_id, entity_id=first.id, mention_count=1))
        await session.commit()
        first_id, second_id, third_id, person_id = first.id, second.id, third.id, person.id

    invalid = await client.post(f"/api/entities/{first_id}/aliases", json={"name": "   "})
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "invalid_alias"

    self_merge = await client.post(
        f"/api/entities/{first_id}/merge", json={"target_entity_id": first_id}
    )
    assert self_merge.status_code == 400
    assert self_merge.json()["error"]["code"] == "invalid_merge"

    alias = await client.post(f"/api/entities/{first_id}/aliases", json={"name": "Shared"})
    assert alias.status_code == 200
    ownership_conflict = await client.post(
        f"/api/entities/{second_id}/aliases", json={"name": "Shared"}
    )
    assert ownership_conflict.status_code == 409
    assert ownership_conflict.json()["error"]["code"] == "alias_conflict"

    missing_alias = await client.delete(f"/api/entities/{first_id}/aliases/999999")
    assert missing_alias.status_code == 404
    assert missing_alias.json()["error"]["code"] == "alias_not_found"

    wrong_alias_owner = await client.delete(
        f"/api/entities/{second_id}/aliases/{alias.json()['alias']['alias_id']}"
    )
    assert wrong_alias_owner.status_code == 404
    assert wrong_alias_owner.json()["error"]["code"] == "alias_not_found"

    type_mismatch = await client.post(
        f"/api/entities/{first_id}/merge", json={"target_entity_id": person_id}
    )
    assert type_mismatch.status_code == 400
    assert type_mismatch.json()["error"]["code"] == "type_mismatch"

    missing_target = await client.post(
        f"/api/entities/{first_id}/merge", json={"target_entity_id": 999999}
    )
    assert missing_target.status_code == 404
    assert missing_target.json()["error"]["code"] == "entity_not_found"

    merged = await client.post(
        f"/api/entities/{first_id}/merge",
        json={"target_entity_id": second_id},
        headers={"Idempotency-Key": "shared-api-key"},
    )
    assert merged.status_code == 200
    incompatible_replay = await client.post(
        f"/api/entities/{third_id}/merge",
        json={"target_entity_id": second_id},
        headers={"Idempotency-Key": "shared-api-key"},
    )
    assert incompatible_replay.status_code == 409
    assert incompatible_replay.json()["error"]["code"] == "idempotency_conflict"

    retired_alias_owner = await client.post(
        f"/api/entities/{first_id}/aliases", json={"name": "Retired owner"}
    )
    assert retired_alias_owner.status_code == 400
    assert retired_alias_owner.json()["error"]["code"] == "entity_retired"

    retired_target = await client.post(
        f"/api/entities/{third_id}/merge", json={"target_entity_id": first_id}
    )
    assert retired_target.status_code == 400
    assert retired_target.json()["error"]["code"] == "entity_retired"


async def test_old_entity_ids_keep_library_and_search_api_scopes(client):
    document_id = await _seed_document(title="Old ID scope")
    async with async_session() as session:
        source = Entity(name="Old scope", entity_type="project")
        target = Entity(name="Canonical scope", entity_type="project")
        session.add_all([source, target])
        await session.flush()
        session.add(DocumentEntity(document_id=document_id, entity_id=source.id, mention_count=1))
        session.add(
            Chunk(
                document_id=document_id,
                position=0,
                content="scope",
                embedding=[0.1] * 768,
            )
        )
        await session.commit()
        source_id, target_id = source.id, target.id

    assert (
        await client.post(f"/api/entities/{source_id}/merge", json={"target_entity_id": target_id})
    ).status_code == 200

    library = await client.get("/api/library", params={"entity": source_id})
    assert library.status_code == 200
    assert [item["id"] for item in library.json()["items"]] == [str(document_id)]

    with patch("lucid.query.service.embed_query", new_callable=AsyncMock) as embed:
        embed.return_value = [0.1] * 768
        search = await client.post(
            "/api/search",
            json={"query": "scope", "scope": {"entity": source_id}},
        )
    assert search.status_code == 200
    assert [item["document_id"] for item in search.json()["results"]] == [str(document_id)]


async def test_mcp_entity_search_uses_one_total_limit(monkeypatch):
    from lucid.graph import service as graph_service
    from lucid.graph.service import EntityResult, EntityTypeGroup
    from lucid.mcp.server import mcp

    calls = []

    async def fake_get_entities(*, query, entity_type, per_type_limit):
        calls.append((query, entity_type, per_type_limit))
        return [
            EntityTypeGroup(
                entity_type="organization",
                entities=[
                    EntityResult(1, "One", "organization", None, 3),
                    EntityResult(2, "Two", "organization", None, 2),
                ],
                total_count=2,
            ),
            EntityTypeGroup(
                entity_type="person",
                entities=[EntityResult(3, "Three", "person", None, 1)],
                total_count=1,
            ),
        ]

    monkeypatch.setattr(graph_service, "get_entities", fake_get_entities)
    tool = next(
        tool.fn for tool in mcp._tool_manager._tools.values() if tool.name == "search_entities"
    )
    result = await tool(query="", entity_type="", limit=2)

    assert calls == [("", "", 2)]
    assert result.count("\n") == 1
    assert "One" in result and "Two" in result and "Three" not in result

    assert await tool(query="", entity_type="", limit=-1) == "No entities found."
    assert calls[-1] == ("", "", 0)


# --- inbox / triage ----------------------------------------------------------


async def _seed_stream(
    kind: StreamKind = StreamKind.email,
    mode: StreamMode = StreamMode.inbox,
) -> uuid.UUID:
    async with async_session() as session:
        stream = Stream(kind=kind, mode=mode, url=f"imap://{uuid.uuid4()}", title="Mailbox")
        session.add(stream)
        await session.commit()
        await session.refresh(stream)
        return stream.id


async def test_inbox_segments(client):
    stream_id = await _seed_stream()
    await _seed_document(
        title="Indexed mail",
        source_name="email",
        stream_id=stream_id,
        external_id="ext-1",
    )

    # all segment → InboxResponse { items: [...], cursor: null }
    resp = await client.get("/api/inbox", params={"segment": "all"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["cursor"] is None
    titles = [r["document"]["title"] for r in body["items"]]
    assert "Indexed mail" in titles

    # quarantine segment is no longer valid on /inbox
    assert (await client.get("/api/inbox", params={"segment": "quarantine"})).status_code == 400

    # invalid segment
    assert (await client.get("/api/inbox", params={"segment": "bogus"})).status_code == 400


async def test_inbox_exposes_triage_score_and_matched_rule(client):
    stream_id = await _seed_stream(kind=StreamKind.rss, mode=StreamMode.inbox)
    doc_id = await _seed_document(
        title="Needs reply",
        source_name="rss",
        stream_id=stream_id,
        external_id="triage-1",
    )
    async with async_session() as session:
        session.add(
            StreamTriageLedger(
                stream_id=stream_id,
                external_id="triage-1",
                document_id=doc_id,
                disposition=TriageDisposition.indexed,
                decided_by_rule="classifier:needs_reply",
                policy_version="v1",
                labels=["needs-reply"],
                scores={"needs-reply": 0.83},
            )
        )
        await session.commit()

    resp = await client.get("/api/inbox", params={"segment": "all"})

    assert resp.status_code == 200
    item = next(row for row in resp.json()["items"] if row["document"]["id"] == str(doc_id))
    assert item["classifier_score"] == 0.83
    assert item["decided_by_rule"] == "classifier:needs_reply"


async def test_quarantine_queue_and_reject(client):
    # capture-mode email stream — quarantine must list it (proves mode filter is gone)
    capture_stream_id = await _seed_stream(kind=StreamKind.email, mode=StreamMode.capture)
    inbox_stream_id = await _seed_stream(kind=StreamKind.rss, mode=StreamMode.inbox)

    async with async_session() as session:
        led_capture = StreamTriageLedger(
            stream_id=capture_stream_id,
            external_id="cap-1",
            disposition=TriageDisposition.quarantined,
            decided_by_rule="bulk",
            policy_version="v1",
            labels=["promotional"],
            scores={"promo": 0.9},
            message_ref={"subject": "Buy now", "from": "promo@example.com"},
        )
        led_inbox = StreamTriageLedger(
            stream_id=inbox_stream_id,
            external_id="inb-1",
            disposition=TriageDisposition.quarantined,
            decided_by_rule="classifier",
            policy_version="v1",
            labels=[],
            scores={"spam": 0.7},
            message_ref={"subject": "RSS spam"},
        )
        session.add_all([led_capture, led_inbox])
        await session.commit()
        cap_id = led_capture.id
        inb_id = led_inbox.id

    # quarantine queue lists items from BOTH stream modes
    resp = await client.get("/api/quarantine")
    assert resp.status_code == 200
    body = resp.json()
    assert body["cursor"] is None
    ledger_ids = {item["ledger_id"] for item in body["items"]}
    assert cap_id in ledger_ids
    assert inb_id in ledger_ids

    # capture-mode item appears with correct subject/sender
    cap_item = next(i for i in body["items"] if i["ledger_id"] == cap_id)
    assert cap_item["subject"] == "Buy now"
    assert cap_item["sender"] == "promo@example.com"

    # detail endpoint
    resp = await client.get(f"/api/quarantine/{cap_id}")
    assert resp.status_code == 200
    detail = resp.json()
    assert detail["ledger_id"] == cap_id
    assert detail["decided_by_rule"] == "bulk"

    # reject via the quarantine router
    resp = await client.post(f"/api/quarantine/{cap_id}/reject", json={"reason": "promotional"})
    assert resp.status_code == 200
    assert resp.json()["rejected"] is True
    async with async_session() as session:
        row = await session.get(StreamTriageLedger, cap_id)
        assert row.disposition == TriageDisposition.rejected
        assert row.review_decision == "rejected"
        assert row.review_reason_code == "promotional"
        assert row.reviewed_at is not None

    # rejected item drops out of the quarantine queue
    resp = await client.get("/api/quarantine")
    assert resp.status_code == 200
    assert cap_id not in {item["ledger_id"] for item in resp.json()["items"]}

    # inbox feed no longer exposes quarantine items
    resp = await client.get("/api/inbox", params={"segment": "all"})
    assert resp.status_code == 200
    for item in resp.json()["items"]:
        assert item.get("disposition") != "pending"

    # unreject restores it to the queue and clears the review decision
    resp = await client.post(f"/api/quarantine/{cap_id}/unreject")
    assert resp.status_code == 200
    assert resp.json()["unrejected"] is True
    async with async_session() as session:
        row = await session.get(StreamTriageLedger, cap_id)
        assert row.disposition == TriageDisposition.quarantined
        assert row.review_decision is None
        assert row.review_reason_code is None
        assert row.reviewed_at is None
    resp = await client.get("/api/quarantine")
    assert cap_id in {item["ledger_id"] for item in resp.json()["items"]}

    # unreject is rejected for an item that is not currently rejected
    resp = await client.post(f"/api/quarantine/{cap_id}/unreject")
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "unreject_failed"


async def test_admit_nonexistent_ledger(client):
    resp = await client.post("/api/quarantine/999999/admit")
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "admit_failed"


# --- ingest ------------------------------------------------------------------


async def test_ingest_url_mocked(client):
    fake_id = uuid.uuid4()
    with (
        patch(
            "lucid.api.routers.ingest.create_pending_url_document",
            new_callable=AsyncMock,
            return_value=fake_id,
        ),
        patch("lucid.api.routers.ingest.ingest_url_by_id") as mock_task,
    ):
        mock_task.defer_async = AsyncMock()
        resp = await client.post("/api/ingest/url", json={"url": "https://example.com"})
    assert resp.status_code == 202
    body = resp.json()
    assert body["status"] == "pending"
    assert "id" in body
    assert "document_id" not in body


@pytest.mark.usefixtures("_mock_ai")
async def test_ingest_note_and_file(client, finish_understanding):
    resp = await client.post("/api/ingest/note", json={"text": "a short note", "title": "note"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "processing"
    identifier = resp.json()["id"]
    detail = (await client.get(f"/api/documents/{identifier}")).json()
    assert detail["processing_stage"] == "understanding"
    for graph_read in ("entities", "links"):
        assert (await client.get(f"/api/documents/{identifier}/{graph_read}")).status_code == 409
    assert await finish_understanding(uuid.UUID(identifier)) == DocumentStatus.ready
    detail = (await client.get(f"/api/documents/{identifier}")).json()
    assert detail["status"] == "ready" and detail["processing_stage"] is None

    fake_id = uuid.uuid4()
    with (
        patch(
            "lucid.api.routers.ingest.create_pending_file_document",
            new_callable=AsyncMock,
            return_value=fake_id,
        ),
        patch("lucid.api.routers.ingest.ingest_document_by_id") as mock_task,
    ):
        mock_task.defer_async = AsyncMock()
        resp = await client.post(
            "/api/ingest/file",
            files={"file": ("hello.txt", b"file body content", "text/plain")},
        )
    assert resp.status_code == 202, resp.text
    assert resp.json()["status"] == "pending"
    assert "id" in resp.json()


# --- inbox modes + archive/unarchive -----------------------------------------


async def test_stream_mode_defaults_by_kind(client):
    # rss → inbox
    resp = await client.post(
        "/api/streams", json={"kind": "rss", "url": "https://feeds.example.com/rss"}
    )
    assert resp.status_code == 200
    assert resp.json()["mode"] == "inbox"


async def test_stream_mode_override_on_create(client):
    resp = await client.post(
        "/api/streams",
        json={"kind": "rss", "url": "https://override.example.com/rss", "mode": "capture"},
    )
    assert resp.status_code == 200
    assert resp.json()["mode"] == "capture"


async def test_patch_stream_mode(client):
    stream_id = str(await _seed_stream(kind=StreamKind.rss, mode=StreamMode.inbox))
    resp = await client.patch(f"/api/streams/{stream_id}", json={"mode": "capture"})
    assert resp.status_code == 200
    assert resp.json()["mode"] == "capture"


async def test_inbox_excludes_capture_mode_streams(client):
    capture_stream_id = await _seed_stream(kind=StreamKind.email, mode=StreamMode.capture)
    inbox_stream_id = await _seed_stream(kind=StreamKind.rss, mode=StreamMode.inbox)

    await _seed_document(
        title="From capture stream",
        source_name="email",
        stream_id=capture_stream_id,
        external_id="cap-1",
    )
    await _seed_document(
        title="From inbox stream",
        source_name="rss",
        stream_id=inbox_stream_id,
        external_id="inb-1",
    )

    resp = await client.get("/api/inbox", params={"segment": "all"})
    assert resp.status_code == 200
    titles = [r["document"]["title"] for r in resp.json()["items"]]
    assert "From inbox stream" in titles
    assert "From capture stream" not in titles


async def test_archive_unarchive_round_trip(client):
    stream_id = await _seed_stream(kind=StreamKind.rss, mode=StreamMode.inbox)
    doc_id = await _seed_document(
        title="Archivable doc",
        source_name="rss",
        stream_id=stream_id,
        external_id="arch-1",
    )

    # Visible in all segment
    resp = await client.get("/api/inbox", params={"segment": "all"})
    titles = [r["document"]["title"] for r in resp.json()["items"]]
    assert "Archivable doc" in titles

    # Archive it
    resp = await client.post(f"/api/inbox/{doc_id}/archive")
    assert resp.status_code == 200
    assert resp.json()["archived"] is True

    # No longer in active segment
    resp = await client.get("/api/inbox", params={"segment": "all"})
    titles = [r["document"]["title"] for r in resp.json()["items"]]
    assert "Archivable doc" not in titles

    # Appears in archived segment, archived_at is set
    resp = await client.get("/api/inbox", params={"segment": "archived"})
    assert resp.status_code == 200
    items = resp.json()["items"]
    archived_item = next((i for i in items if i["document"]["title"] == "Archivable doc"), None)
    assert archived_item is not None
    assert archived_item["archived_at"] is not None

    # Unarchive
    resp = await client.post(f"/api/inbox/{doc_id}/unarchive")
    assert resp.status_code == 200
    assert resp.json()["unarchived"] is True

    # Back in active segment
    resp = await client.get("/api/inbox", params={"segment": "all"})
    titles = [r["document"]["title"] for r in resp.json()["items"]]
    assert "Archivable doc" in titles

    # archived_at is null again
    resp = await client.get("/api/inbox", params={"segment": "archived"})
    archived_titles = [r["document"]["title"] for r in resp.json()["items"]]
    assert "Archivable doc" not in archived_titles


async def test_archive_not_found(client):
    resp = await client.post(f"/api/inbox/{uuid.uuid4()}/archive")
    assert resp.status_code == 404


async def test_bulk_archive_validates_request_document_ids(client):
    for body in ({}, {"document_ids": []}, {"document_ids": ["not-a-uuid"]}):
        resp = await client.post("/api/inbox/archive", json=body)
        assert resp.status_code == 422
        assert resp.json()["error"]["code"] == "validation_error"


async def test_bulk_archive_normalizes_duplicate_ids(client):
    stream_id = await _seed_stream(kind=StreamKind.rss, mode=StreamMode.inbox)
    first_id = await _seed_document(
        title="First bulk document", source_name="rss", stream_id=stream_id, external_id="bulk-1"
    )
    second_id = await _seed_document(
        title="Second bulk document", source_name="rss", stream_id=stream_id, external_id="bulk-2"
    )

    resp = await client.post(
        "/api/inbox/archive",
        json={"document_ids": [str(first_id), str(first_id), str(second_id)]},
    )
    assert resp.status_code == 200
    assert resp.json() == {"affected_document_ids": [str(first_id), str(second_id)]}


async def test_bulk_archive_rejects_unknown_or_non_inbox_documents_atomically(client):
    inbox_stream_id = await _seed_stream(kind=StreamKind.rss, mode=StreamMode.inbox)
    capture_stream_id = await _seed_stream(kind=StreamKind.email, mode=StreamMode.capture)
    active_id = await _seed_document(
        title="Active bulk document",
        source_name="rss",
        stream_id=inbox_stream_id,
        external_id="bulk-1",
    )
    capture_id = await _seed_document(
        title="Capture document",
        source_name="email",
        stream_id=capture_stream_id,
        external_id="cap-1",
    )

    for invalid_id in (uuid.uuid4(), capture_id):
        resp = await client.post(
            "/api/inbox/archive",
            json={"document_ids": [str(active_id), str(invalid_id)]},
        )
        assert resp.status_code == 409
        assert resp.json()["error"]["code"] == "invalid_inbox_transition"

        async with async_session() as session:
            active = await session.get(Document, active_id)
            assert active.archived_at is None


async def test_bulk_archive_and_unarchive_transition_all_documents(client):
    stream_id = await _seed_stream(kind=StreamKind.rss, mode=StreamMode.inbox)
    first_id = await _seed_document(
        title="First transition document",
        source_name="rss",
        stream_id=stream_id,
        external_id="transition-1",
    )
    second_id = await _seed_document(
        title="Second transition document",
        source_name="rss",
        stream_id=stream_id,
        external_id="transition-2",
    )
    document_ids = [str(first_id), str(second_id)]

    archive = await client.post("/api/inbox/archive", json={"document_ids": document_ids})
    assert archive.status_code == 200
    assert archive.json() == {"affected_document_ids": document_ids}

    async with async_session() as session:
        assert (await session.get(Document, first_id)).archived_at is not None
        assert (await session.get(Document, second_id)).archived_at is not None

    unarchive = await client.post("/api/inbox/unarchive", json={"document_ids": document_ids})
    assert unarchive.status_code == 200
    assert unarchive.json() == {"affected_document_ids": document_ids}

    async with async_session() as session:
        assert (await session.get(Document, first_id)).archived_at is None
        assert (await session.get(Document, second_id)).archived_at is None


async def test_bulk_unarchive_rejects_active_documents_atomically(client):
    stream_id = await _seed_stream(kind=StreamKind.rss, mode=StreamMode.inbox)
    first_id = await _seed_document(
        title="Archived transition document",
        source_name="rss",
        stream_id=stream_id,
        external_id="transition-1",
    )
    active_id = await _seed_document(
        title="Active transition document",
        source_name="rss",
        stream_id=stream_id,
        external_id="transition-2",
    )
    assert (await client.post(f"/api/inbox/{first_id}/archive")).status_code == 200

    resp = await client.post(
        "/api/inbox/unarchive",
        json={"document_ids": [str(first_id), str(active_id)]},
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "invalid_inbox_transition"

    async with async_session() as session:
        assert (await session.get(Document, first_id)).archived_at is not None


async def test_snooze_api_hides_item_and_requires_current_schedule_for_cancel(client):
    stream_id = await _seed_stream(kind=StreamKind.rss, mode=StreamMode.inbox)
    document_id = await _seed_document(
        title="Reminder item",
        source_name="rss",
        stream_id=stream_id,
        external_id="snooze-1",
    )
    until = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    response = await client.post(
        f"/api/inbox/{document_id}/snooze",
        json={"snoozed_until": until, "expected_snoozed_until": None},
    )
    assert response.status_code == 200
    scheduled_until = response.json()["snoozed_until"]
    replacement_until = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    replacement = await client.post(
        f"/api/inbox/{document_id}/snooze",
        json={"snoozed_until": replacement_until, "expected_snoozed_until": scheduled_until},
    )
    assert replacement.status_code == 200
    replacement_schedule = replacement.json()["snoozed_until"]

    focus = await client.get("/api/inbox?segment=all")
    assert str(document_id) not in [item["document"]["id"] for item in focus.json()["items"]]
    snoozed = await client.get("/api/inbox?segment=snoozed")
    assert str(document_id) in [item["document"]["id"] for item in snoozed.json()["items"]]

    stale = await client.request(
        "DELETE",
        f"/api/inbox/{document_id}/snooze",
        json={"expected_snoozed_until": scheduled_until},
    )
    assert stale.status_code == 409
    cancelled = await client.request(
        "DELETE",
        f"/api/inbox/{document_id}/snooze",
        json={"expected_snoozed_until": replacement_schedule},
    )
    assert cancelled.status_code == 200
