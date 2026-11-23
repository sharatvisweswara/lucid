"""Real isolated Postgres Activity/API integration; providers are always mocked."""

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from sqlalchemy import select, text

from hermione.activity import recording
from hermione.activity.service import list_activity, prune_activity
from hermione.api.app import create_app
from hermione.db import async_session
from hermione.ingest.service import ingest_note
from hermione.llm import SummaryResult
from hermione.models.knowledge import ActivityEvent, DocumentStatus, Stream, StreamKind


async def emit(run_id=None, **kwargs):
    await recording.record(
        run_id=run_id or str(uuid.uuid4()),
        category="processing",
        status="succeeded",
        stage="result",
        **kwargs,
    )


@pytest.fixture
def mock_ai(monkeypatch):
    async def embed(texts):
        return [[0.1, 0.2, 0.3] for _ in texts]

    monkeypatch.setattr("hermione.ingest.service.embed_texts", embed)
    monkeypatch.setattr(
        "hermione.ingest.service.summarize",
        AsyncMock(return_value=SummaryResult(summary="Fixture", abstract="Fixture")),
    )
    monkeypatch.setattr("hermione.ingest.service.extract_entities", AsyncMock(return_value=[]))
    monkeypatch.setattr("hermione.ingest.service.derive_title", AsyncMock(return_value="Fixture"))


async def stream_fixture(kind=StreamKind.rss):
    async with async_session() as session:
        stream = Stream(
            kind=kind,
            url="https://fixture.invalid/feed",
            enabled=True,
            title="Fixture source",
            config={},
        )
        session.add(stream)
        await session.commit()
        return stream


async def events():
    async with async_session() as session:
        return list(
            (await session.scalars(select(ActivityEvent).order_by(ActivityEvent.id))).all()
        )


async def test_pagination_identical_timestamps_with_insert():
    for _ in range(7):
        await emit()
    at = datetime.now(UTC)
    async with async_session() as session:
        await session.execute(text("UPDATE activity_events SET occurred_at=:at"), {"at": at})
        await session.commit()
    original = [str(e.id) for e in reversed(await events())]
    first = await list_activity(limit=3)
    await emit()
    second = await list_activity(limit=3, before=first["next_cursor"])
    third = await list_activity(limit=3, before=second["next_cursor"])
    identifiers = [e["id"] for page in (first, second, third) for e in page["items"]]
    assert identifiers == original
    assert len(identifiers) == len(set(identifiers))
    assert third["next_cursor"] is None


async def test_api_filters_limits_cursors_and_run_id():
    run_id = str(uuid.uuid4())
    await emit(run_id=run_id)
    await emit(parent_run_id=run_id)
    await emit()
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        for params in (
            {"limit": 0},
            {"limit": 101},
            {"category": "secret"},
            {"status": "ready"},
            {"before": "!!"},
            {"before": "YWN0aXZpdHk6MTo5OTk5OTk5OTk5OTk5OTk5OTk5OTk5"},
            {"run_id": "bad"},
            {"run_id": "job:9223372036854775808"},
        ):
            response = await client.get("/api/activity", params=params)
            assert response.status_code in (400, 422), response.text
        response = await client.get(
            "/api/activity",
            params={"run_id": run_id, "category": "processing", "status": "succeeded"},
        )
        assert response.status_code == 200
        body = response.json()
        assert len(body["items"]) == 2
        assert body["history_started_at"]
        assert body["worker_status"] == "offline"
        assert isinstance(body["items"][0]["id"], str)
        assert body["items"][0]["counts"] == {}


async def test_pipeline_stages_optional_failure_private_error_and_transaction(
    mock_ai, monkeypatch
):
    secret = "secret-body https://host/private?token=credential password=raw"
    monkeypatch.setattr(
        "hermione.ingest.service.extract_entities", AsyncMock(side_effect=RuntimeError(secret))
    )
    result = await asyncio.wait_for(ingest_note("Fixture note", title="Fixture"), timeout=5)
    assert result.status == DocumentStatus.ready
    journal = await events()
    assert len({e.run_id for e in journal}) == 1
    assert any(e.stage == "entities" and e.status == "failed" for e in journal)
    assert journal[-1].status == "succeeded"
    for name in (
        "normalize",
        "chunk",
        "embed",
        "summarize",
        "title",
        "relationships",
        "references",
    ):
        assert any(e.stage == name and e.status == "running" for e in journal)
    encoded = json.dumps((await list_activity())["items"], default=str)
    assert secret not in encoded and "credential" not in encoded and "secret-body" not in encoded
    assert all(e.document_id == str(result.doc_id) for e in journal if e.stage != "acquire")
    # Independent inserts completed while doc/source rows were still uncommitted:
    # this would time out if the journal had document/source foreign keys.
    assert journal[-1].counts["chunks"] >= 1


async def test_failed_embedding_preserves_swallowed_failure(mock_ai, monkeypatch):
    monkeypatch.setattr(
        "hermione.ingest.service.embed_texts",
        AsyncMock(side_effect=RuntimeError("private provider payload")),
    )
    result = await ingest_note("Fixture failure")
    assert result.status == DocumentStatus.failed
    journal = await events()
    assert journal[-1].status == "failed"
    assert any(e.stage == "embed" and e.status == "failed" for e in journal)
    assert "private provider payload" not in json.dumps(
        (await list_activity())["items"], default=str
    )


async def test_inline_work_active_then_cancelled(mock_ai, monkeypatch):
    entered = asyncio.Event()

    async def slow_embed(texts):
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr("hermione.ingest.service.embed_texts", slow_embed)
    task = asyncio.create_task(ingest_note("Slow fixture"))
    await asyncio.wait_for(entered.wait(), timeout=5)
    try:
        feed = await list_activity(category="sync", status="skipped")
        assert feed["items"] == []
        assert len(feed["active"]) == 1
        assert feed["active"][0]["status"] == "running"
        assert feed["active"][0]["stage"] == "embed"
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert (await events())[-1].status == "interrupted"
    assert (await list_activity())["active"] == []


async def test_expired_direct_lease_reconciles_once():
    run_id = str(uuid.uuid4())
    await recording.record(run_id=run_id, category="processing", status="running", stage="embed")
    async with async_session() as session:
        await session.execute(
            text("UPDATE activity_runs SET lease_until=clock_timestamp()-interval '1 second'")
        )
        await session.commit()
    assert (await list_activity())["items"][0]["status"] == "interrupted"
    count = len(await events())
    await list_activity()
    assert len(await events()) == count


async def test_journal_unavailable_preserves_ingestion_and_bounds_retries(mock_ai, monkeypatch):
    original = recording.async_session
    mock = AsyncMock(side_effect=RuntimeError("private SQL details"))
    # A failing session factory must not affect the ingest factory or call once per stage.
    monkeypatch.setattr(recording, "async_session", mock)
    result = await ingest_note("Telemetry unavailable fixture")
    assert result.status == DocumentStatus.ready
    assert mock.call_count == 1
    monkeypatch.setattr(recording, "async_session", original)


async def test_no_result_rss_and_swallowed_fetch_failure():
    from hermione.streams.service import poll_rss_stream

    stream = await stream_fixture()
    with patch(
        "hermione.ingest.streams.rss.fetch_feed", AsyncMock(return_value=([], None, None, False))
    ):
        await poll_rss_stream(stream)
    journal = await events()
    assert journal[-1].status == "succeeded"
    assert journal[-1].counts == {"discovered": 0}
    assert "no new" in journal[-1].message
    with patch(
        "hermione.ingest.streams.rss.fetch_feed", AsyncMock(side_effect=RuntimeError("SECRET"))
    ):
        await poll_rss_stream(stream)
    assert (await events())[-1].status == "failed"
    assert "SECRET" not in json.dumps((await list_activity())["items"], default=str)


async def test_native_queue_to_stage_to_result_and_legacy_snapshot(mock_ai):
    from hermione.workers import app
    from hermione.workers.pipeline import process_note

    # Native queue work is real; model functions are fixtures.
    async with app.open_async():
        job_id = await process_note.defer_async(text="Native fixture", title="Fixture")
        queued = await list_activity()
        assert queued["items"][0]["status"] == "queued"
        assert queued["active"][0]["status"] == "queued"
        await app.run_worker_async(wait=False, queues=["default"], concurrency=1)
    journal = await events()
    run = [e for e in journal if e.run_id == f"job:{job_id}"]
    assert [e.status for e in run][:2] == ["queued", "running"]
    assert any(e.stage == "embed" for e in run)
    assert run[-1].status == "succeeded"
    assert (await list_activity())["active"] == []
    # Existing native work has current visibility without a historical backfill.
    async with async_session() as session:
        await session.execute(
            text("ALTER TABLE procrastinate_jobs DISABLE TRIGGER hermione_activity_queue")
        )
        row = await session.execute(
            text(
                "INSERT INTO procrastinate_jobs(task_name,queue_name,args) "
                "VALUES ('process_note','default','{}') RETURNING id"
            )
        )
        legacy_id = row.scalar_one()
        await session.execute(
            text("ALTER TABLE procrastinate_jobs ENABLE TRIGGER hermione_activity_queue")
        )
        await session.commit()
    legacy = (await list_activity())["active"][0]
    assert legacy["id"] == f"native:{legacy_id}"
    assert legacy["status"] == "queued"


async def test_native_cancellation_and_stale_worker_no_false_success():
    async with async_session() as session:
        result = await session.execute(
            text(
                "INSERT INTO procrastinate_jobs(task_name,queue_name,args) "
                "VALUES ('poll_stream','poll','{}') RETURNING id"
            )
        )
        job_id = result.scalar_one()
        await session.execute(
            text("UPDATE procrastinate_jobs SET status='doing' WHERE id=:id"), {"id": job_id}
        )
        await session.execute(
            text("UPDATE activity_events SET occurred_at=clock_timestamp()-interval '5 minutes'")
        )
        await session.execute(
            text("UPDATE activity_runs SET updated_at=clock_timestamp()-interval '5 minutes'")
        )
        await session.commit()
    feed = await list_activity()
    assert feed["worker_status"] == "offline"
    assert feed["active"][0]["status"] == "interrupted"
    assert feed["items"][0]["status"] == "interrupted"
    async with async_session() as session:
        await session.execute(
            text("UPDATE procrastinate_jobs SET status='aborted' WHERE id=:id"), {"id": job_id}
        )
        await session.commit()
    assert (await list_activity())["active"] == []
    assert not any(e.status == "succeeded" for e in await events())


async def test_privacy_metadata_allowlist_and_pruning():
    await emit(
        source_name="https://fixture/?token=SECRET",
        counts={"processed": 2, "raw": "SECRET", "failed": -1},
    )
    row = (await events())[0]
    assert row.source_name == "[link]" and row.counts == {"processed": 2}
    async with async_session() as session:
        await session.execute(
            text("UPDATE activity_events SET occurred_at=:at"),
            {"at": datetime.now(UTC) - timedelta(days=31)},
        )
        await session.commit()
    assert await prune_activity() == 1
    assert await events() == []


async def test_serialized_identifier_commit_order_blocks_keyset_gap():
    """A pending transaction cannot allocate an ID behind an already paged insert."""
    async with async_session() as first, async_session() as second:
        pending = await first.execute(
            text("""
            INSERT INTO activity_events(run_id,category,status,stage,title,message,counts)
            VALUES (:run,'sync','succeeded','result','Fixture','Fixture','{}') RETURNING id
        """),
            {"run": str(uuid.uuid4())},
        )
        first_id = pending.scalar_one()
        started = asyncio.Event()

        async def insert_second():
            started.set()
            result = await second.execute(
                text("""
                INSERT INTO activity_events(run_id,category,status,stage,title,message,counts)
                VALUES (:run,'sync','succeeded','result','Fixture','Fixture','{}') RETURNING id
            """),
                {"run": str(uuid.uuid4())},
            )
            await second.commit()
            return result.scalar_one()

        task = asyncio.create_task(insert_second())
        await started.wait()
        assert (await list_activity())["items"] == []
        assert not task.done()
        await first.commit()
        second_id = await asyncio.wait_for(task, timeout=3)
        assert second_id > first_id
        feed = await list_activity(limit=1)
        assert feed["items"][0]["id"] == str(second_id)
        older = await list_activity(limit=1, before=feed["next_cursor"])
        assert older["items"][0]["id"] == str(first_id)


async def test_native_delete_cancel_persists_unknown_outcome():
    async with async_session() as session:
        job_id = await session.scalar(
            text("""
            INSERT INTO procrastinate_jobs(task_name,queue_name,args)
            VALUES ('process_note','default','{}') RETURNING id
        """)
        )
        await session.execute(
            text("SELECT procrastinate_cancel_job_v1(:id,false,true)"), {"id": job_id}
        )
        await session.commit()
    journal = await events()
    assert journal[-1].run_id == f"job:{job_id}"
    assert journal[-1].status == "interrupted"
    assert (await list_activity())["active"] == []


async def test_selective_email_outcome_measured_without_body_fetch():
    from types import SimpleNamespace

    from hermione.ingest.streams.imap import ImapMessageMetadata, ImapMetadataPoll
    from hermione.streams.service import poll_email_stream

    stream = await stream_fixture(StreamKind.email)
    stream.config = {"username": "fixture", "mailboxes": ["INBOX"]}
    conn = SimpleNamespace(logout=AsyncMock())
    metadata = ImapMetadataPoll(
        records=(ImapMessageMetadata("INBOX", 2, 9, "<fixture@invalid>", ("\\Seen",)),),
        cursor={"uidvalidity": 2, "highest_uid": 9, "pending_metadata_uids": [], "resync": None},
    )
    with (
        patch("hermione.streams.service.resolve_stream_secret", AsyncMock(return_value="SECRET")),
        patch("hermione.ingest.streams.imap.connect_imap", AsyncMock(return_value=conn)),
        patch("hermione.ingest.streams.imap.poll_imap_metadata", AsyncMock(return_value=metadata)),
        patch("hermione.ingest.streams.imap.refresh_imap_flags", AsyncMock(return_value={})),
        patch("hermione.ingest.streams.imap.fetch_imap_message_body", AsyncMock()) as body,
    ):
        await poll_email_stream(stream)
    body.assert_not_awaited()
    result = (await events())[-1]
    assert result.status == "succeeded"
    assert result.counts["body_fetches"] == 0
    assert result.counts["metadata_fetches"] == 1
    assert result.counts["skipped_new"] == 1
    assert result.counts["indexed"] == 0
    assert "pending_backlog" not in result.counts


async def test_immediate_queue_rolls_back_with_source_and_scheduler_records_queue():
    from hermione.streams.queue import enqueue_stream_poll
    from hermione.workers import app
    from hermione.workers.streams import scheduler_tick

    async with async_session() as session:
        stream = Stream(
            kind=StreamKind.rss, title="Rollback fixture", url="https://fixture.invalid/feed"
        )
        session.add(stream)
        await session.flush()
        await enqueue_stream_poll(stream, session=session)
        await session.rollback()
    assert await events() == []
    stream = await stream_fixture()
    async with app.open_async():
        await scheduler_tick(timestamp=int(datetime.now(UTC).timestamp()))
    queued = (await events())[-1]
    assert queued.stage == "queue" and queued.status == "queued"
    assert queued.stream_id == str(stream.id)


async def test_fresh_and_repeated_migrate_only_activity_test_database():
    """Use the fixture's explicit disposable DB, never create another test DB."""
    import logging
    import os

    import hermione.db as db
    from hermione.config import settings
    from hermione.migrate import _apply_queue_schema, _apply_relational_schema
    from hermione.models.knowledge import Base

    assert settings.database_url == os.environ.get(
        "TEST_DATABASE_URL", "postgresql+psycopg://hermione:hermione@127.0.0.1:19432/hermione_test"
    )
    logger_states = {
        name: logger.disabled
        for name, logger in logging.Logger.manager.loggerDict.items()
        if isinstance(logger, logging.Logger)
    }
    async with db.engine.begin() as conn:
        had_version = await conn.scalar(text("SELECT to_regclass('alembic_version')"))
        versions = (
            list((await conn.execute(text("SELECT version_num FROM alembic_version"))).scalars())
            if had_version
            else []
        )
        await conn.run_sync(Base.metadata.drop_all)
        await conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    try:
        await asyncio.to_thread(_apply_relational_schema)
        await asyncio.to_thread(_apply_queue_schema)
        await asyncio.to_thread(_apply_relational_schema)
        await asyncio.to_thread(_apply_queue_schema)
        assert await events() == []
        await emit()
        assert len(await events()) == 1
    finally:
        # Alembic's fileConfig and version table must not leak into health/logging tests.
        for name, logger in logging.Logger.manager.loggerDict.items():
            if isinstance(logger, logging.Logger):
                logger.disabled = logger_states.get(name, False)
        async with db.engine.begin() as conn:
            await conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
            if had_version:
                await conn.execute(text("CREATE TABLE alembic_version(version_num varchar(32))"))
                for version in versions:
                    await conn.execute(
                        text("INSERT INTO alembic_version VALUES (:version)"), {"version": version}
                    )


async def test_activity_read_deadline_cancels_work_and_hides_db_error(monkeypatch):
    import hermione.activity.service as service

    cancelled = asyncio.Event()

    async def blocked():
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    monkeypatch.setattr(service, "ACTIVITY_READ_SECONDS", 0.02)
    monkeypatch.setattr(service, "_native_state", blocked)
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/activity")
        assert response.status_code == 503
        assert cancelled.is_set()
        monkeypatch.setattr(
            service, "_current_events", AsyncMock(side_effect=RuntimeError("SQL SECRET"))
        )
        monkeypatch.setattr(service, "_native_state", AsyncMock(return_value=("unknown", [])))
        response = await client.get("/api/activity")
        assert response.status_code == 503
        assert "SECRET" not in response.text


async def test_retention_cap_and_projection_cleanup_are_bounded():
    async with async_session() as session:
        await session.execute(
            text("""
            INSERT INTO activity_events(run_id,category,status,stage,title,message,counts)
            SELECT md5(n::text)::uuid::text,'sync','succeeded','result','Fixture','Fixture','{}'
            FROM generate_series(1,51005) n
        """)
        )
        await session.commit()
    assert await prune_activity() == 1000
    assert await prune_activity() == 5
    assert await prune_activity() == 0
    async with async_session() as session:
        assert await session.scalar(text("SELECT count(*) FROM activity_events")) == 50000
        assert await session.scalar(text("SELECT count(*) FROM activity_runs")) == 50000
    # Reads should use open-run projection/indexes rather than grouping all 50k events.
    feed = await list_activity()
    assert len(feed["items"]) == 50
    assert feed["active"] == []


async def test_swallowed_invalid_model_output_is_visible_without_changing_result(
    mock_ai, monkeypatch
):
    from hermione.llm import _parse_entity_json

    async def invalid_entities(*args, **kwargs):
        return _parse_entity_json("PRIVATE invalid provider payload")

    monkeypatch.setattr("hermione.ingest.service.extract_entities", invalid_entities)
    result = await ingest_note("Fixture malformed optional model response")
    assert result.status == DocumentStatus.ready
    journal = await events()
    assert any(e.stage == "entities" and e.status == "failed" for e in journal)
    assert journal[-1].status == "succeeded"
    assert "PRIVATE" not in json.dumps((await list_activity())["items"], default=str)


async def test_native_state_failure_is_503_even_with_existing_journal(monkeypatch):
    import hermione.activity.service as service

    await recording.record(
        run_id="job:123", job_id=123, category="processing", status="running", stage="embed"
    )
    monkeypatch.setattr(
        service, "_native_state", AsyncMock(side_effect=RuntimeError("PRIVATE DB"))
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        response = await client.get("/api/activity")
    assert response.status_code == 503
    assert "PRIVATE" not in response.text


async def test_native_snapshot_completion_race_and_retry_do_not_fabricate_running(monkeypatch):
    import hermione.activity.service as service

    async with async_session() as session:
        worker_id = await session.scalar(
            text("INSERT INTO procrastinate_workers DEFAULT VALUES RETURNING id")
        )
        job_id = await session.scalar(
            text("""
            INSERT INTO procrastinate_jobs(task_name,queue_name,args,status,worker_id)
            VALUES ('process_note','default','{}','doing',:worker) RETURNING id
        """),
            {"worker": worker_id},
        )
        await session.commit()
    original = service._native_state

    async def finish_after_snapshot():
        state = await original()
        await recording.record(
            run_id=f"job:{job_id}",
            job_id=job_id,
            category="processing",
            status="succeeded",
            stage="result",
        )
        return state

    try:
        monkeypatch.setattr(service, "_native_state", finish_after_snapshot)
        feed = await list_activity()
        assert feed["worker_status"] == "online"
        assert feed["active"] == []
        monkeypatch.setattr(service, "_native_state", original)
        assert (await list_activity())["active"] == []
        async with async_session() as session:
            await session.execute(
                text("UPDATE procrastinate_jobs SET status='todo' WHERE id=:id"), {"id": job_id}
            )
            await session.commit()
        active = (await list_activity())["active"]
        assert len(active) == 1 and active[0]["status"] == "queued"
        # A retry remains visible if the native queue's fail-open journal hook
        # could not append its newer queued/start event.
        await recording.record(
            run_id=f"job:{job_id}",
            job_id=job_id,
            category="processing",
            status="failed",
            stage="result",
        )
        async with async_session() as session:
            await session.execute(
                text("UPDATE procrastinate_jobs SET status='failed' WHERE id=:id"), {"id": job_id}
            )
            await session.commit()
        async with async_session() as session:
            await session.execute(
                text("ALTER TABLE procrastinate_jobs DISABLE TRIGGER hermione_activity_queue")
            )
            await session.execute(
                text("UPDATE procrastinate_jobs SET status='todo' WHERE id=:id"), {"id": job_id}
            )
            await session.execute(
                text("ALTER TABLE procrastinate_jobs ENABLE TRIGGER hermione_activity_queue")
            )
            await session.commit()
        active = (await list_activity())["active"]
        assert len(active) == 1 and active[0]["status"] == "queued"
        assert active[0]["stage"] == "queue"
    finally:
        async with async_session() as session:
            await session.execute(
                text("DELETE FROM procrastinate_jobs WHERE id=:id"), {"id": job_id}
            )
            await session.execute(
                text("DELETE FROM procrastinate_workers WHERE id=:id"), {"id": worker_id}
            )
            await session.commit()
