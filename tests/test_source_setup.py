"""Source setup uses local doubles only; queue assertions use real isolated Postgres."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from hermione.api.app import app as api
from hermione.db import async_session
from hermione.ingest.streams import slack
from hermione.models.knowledge import EncryptedSecret, Stream, StreamKind
from hermione.streams import setup
from hermione.streams.queue import SyncQueueError, enqueue_stream_poll, sync_statuses
from hermione.streams.service import create_stream

KEY = "r7gp2N-4eaDeTHgrkh4KvQaM2MQv5c0A6A5jDFR5wJ0="
SECRET = "private-test-credential"
CONFIG = {
    "host": "imap.fixture.invalid",
    "port": 993,
    "username": "fixture",
    "mailboxes": ["INBOX", "Knowledge"],
}


@pytest.fixture(autouse=True)
def encryption(monkeypatch):
    monkeypatch.setenv("HERMIONE_ENCRYPTION_KEY", KEY)


@pytest.fixture
async def client():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api), base_url="http://test"
    ) as c:
        yield c


def fake_imap(*, auth="OK", mailbox="OK", hello=None):
    conn = SimpleNamespace(
        wait_hello_from_server=hello or AsyncMock(),
        login=AsyncMock(return_value=SimpleNamespace(result=auth)),
        examine=AsyncMock(return_value=SimpleNamespace(result=mailbox)),
        protocol=SimpleNamespace(
            transport=Mock(), tasks={asyncio.create_task(asyncio.sleep(1000))}
        ),
        _client_task=asyncio.create_task(asyncio.sleep(1000)),
    )
    return conn


async def counts():
    async with async_session() as session:
        return (
            await session.scalar(select(func.count()).select_from(Stream)),
            await session.scalar(select(func.count()).select_from(EncryptedSecret)),
            await session.scalar(text("SELECT count(*) FROM procrastinate_jobs")),
        )


@pytest.mark.parametrize("failure", ["auth", "mailbox", "timeout", "unreachable", "tls"])
async def test_email_failure_is_safe_and_leaves_no_source_secret_or_job(client, failure, caplog):
    conn = fake_imap(
        auth="NO" if failure == "auth" else "OK", mailbox="NO" if failure == "mailbox" else "OK"
    )
    if failure == "timeout":
        conn.wait_hello_from_server.side_effect = TimeoutError(SECRET)
    if failure == "unreachable":
        conn.wait_hello_from_server.side_effect = OSError(SECRET)
    if failure == "tls":
        import ssl

        conn.wait_hello_from_server.side_effect = ssl.SSLCertVerificationError(SECRET)
    with (
        patch("hermione.ingest.streams.imap._assert_public_host"),
        patch("aioimaplib.IMAP4_SSL", return_value=conn),
    ):
        response = await client.post(
            "/api/streams/email",
            json={
                **{k: v for k, v in CONFIG.items() if k != "mailboxes"},
                "mailboxes": "INBOX, Knowledge",
                "password": SECRET,
            },
        )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "source_validation_failed"
    assert SECRET not in response.text
    assert SECRET not in caplog.text
    assert await counts() == (0, 0, 0)
    conn.protocol.transport.close.assert_called_once()
    assert conn._client_task.cancelled()
    assert all(task.cancelled() for task in conn.protocol.tasks)
    if failure == "mailbox":
        assert "Mailbox" in response.text
    if failure == "auth":
        assert "Authentication" in response.text


async def test_email_success_read_only_validates_then_atomically_queues(client):
    conn = fake_imap()

    conn.login.side_effect = lambda *a: SimpleNamespace(result="OK")
    with (
        patch("hermione.ingest.streams.imap._assert_public_host"),
        patch("aioimaplib.IMAP4_SSL", return_value=conn),
    ):
        response = await client.post(
            "/api/streams/email",
            json={
                "host": CONFIG["host"],
                "username": "fixture",
                "password": SECRET,
                "mailboxes": "INBOX, Knowledge",
            },
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sync_status"] == "queued"
    assert body["capture_status"]["strategy"] == "starred"
    assert conn.examine.await_args_list[0].args == ('"INBOX"',)
    assert conn.examine.await_args_list[1].args == ('"Knowledge"',)
    assert not hasattr(conn, "uid")  # validation cannot fetch metadata or bodies
    conn.protocol.transport.close.assert_called_once()
    assert await counts() == (1, 1, 1)
    assert SECRET not in response.text
    async with async_session() as session:
        job = (
            await session.execute(
                text("SELECT task_name, queue_name, queueing_lock, args FROM procrastinate_jobs")
            )
        ).one()
        secret = await session.scalar(select(EncryptedSecret))
    assert job.task_name == "poll_stream" and job.queue_name == "poll"
    assert job.queueing_lock == f"poll:{body['id']}"
    assert job.args == {"stream_id": body["id"]}
    assert secret.ciphertext != SECRET
    listed = await client.get("/api/streams")
    assert listed.json()[0]["sync_status"] == "queued"


async def test_validation_total_timeout_and_cancellation_close_client(monkeypatch):
    monkeypatch.setattr(setup, "VALIDATION_TIMEOUT_SECONDS", 0.01)
    conn = fake_imap()

    # AsyncMock side effects must await the wait rather than return a coroutine.
    async def wait():
        await asyncio.sleep(1000)

    conn.wait_hello_from_server.side_effect = wait
    with (
        patch("hermione.ingest.streams.imap._assert_public_host"),
        patch("aioimaplib.IMAP4_SSL", return_value=conn),
        pytest.raises(setup.SourceValidationError, match="timed out"),
    ):
        await setup.validate_source(StreamKind.email, "imap://fixture", CONFIG, SECRET)
    conn.protocol.transport.close.assert_called_once()
    assert conn._client_task.cancelled()
    assert all(task.cancelled() for task in conn.protocol.tasks)

    monkeypatch.setattr(setup, "VALIDATION_TIMEOUT_SECONDS", 15)
    entered = asyncio.Event()

    async def examining(*args):
        entered.set()
        await asyncio.sleep(1000)

    conn = fake_imap()
    conn.examine.side_effect = examining
    with (
        patch("hermione.ingest.streams.imap._assert_public_host"),
        patch("aioimaplib.IMAP4_SSL", return_value=conn),
    ):
        task = asyncio.create_task(
            setup.validate_source(StreamKind.email, "imap://fixture", CONFIG, SECRET)
        )
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    conn.protocol.transport.close.assert_called_once()
    assert conn._client_task.cancelled()
    assert all(task.cancelled() for task in conn.protocol.tasks)


async def test_provider_io_has_no_open_database_transaction(monkeypatch):
    from sqlalchemy import event

    import hermione.db as db

    transactions = set()

    def begin(conn):
        transactions.add(id(conn))

    def end(conn):
        transactions.discard(id(conn))

    event.listen(db.engine.sync_engine, "begin", begin)
    event.listen(db.engine.sync_engine, "commit", end)
    event.listen(db.engine.sync_engine, "rollback", end)

    async def validation(*args):
        assert not transactions

    monkeypatch.setattr(setup, "validate_source", validation)
    try:
        await setup.connect_source(
            kind=StreamKind.email, url="imap://fixture", config=CONFIG, secret_value=SECRET
        )
    finally:
        event.remove(db.engine.sync_engine, "begin", begin)
        event.remove(db.engine.sync_engine, "commit", end)
        event.remove(db.engine.sync_engine, "rollback", end)


async def test_queue_failure_rolls_back_everything_and_retry_succeeds(client, monkeypatch):
    monkeypatch.setattr(setup, "validate_source", AsyncMock(return_value=None))
    from hermione.workers.streams import poll_stream

    body = {"host": CONFIG["host"], "username": "fixture", "password": SECRET}
    with patch.object(
        poll_stream,
        "configure",
        return_value=SimpleNamespace(defer_async=AsyncMock(side_effect=RuntimeError(SECRET))),
    ):
        failed = await client.post("/api/streams/email", json=body)
    assert failed.status_code == 503
    assert failed.json()["error"]["code"] == "sync_queue_unavailable"
    assert SECRET not in failed.text
    assert await counts() == (0, 0, 0)
    retried = await client.post("/api/streams/email", json=body)
    assert retried.status_code == 200
    assert await counts() == (1, 1, 1)


async def test_concurrent_duplicate_create_rolls_back_losing_secret(monkeypatch):
    monkeypatch.setattr(setup, "validate_source", AsyncMock(return_value=None))

    async def create():
        return await setup.connect_source(
            kind=StreamKind.email, url="imap://fixture", config=CONFIG, secret_value=SECRET
        )

    outcomes = await asyncio.gather(create(), create(), return_exceptions=True)
    assert sum(isinstance(o, Stream) for o in outcomes) == 1
    assert sum(isinstance(o, IntegrityError) for o in outcomes) == 1
    assert await counts() == (1, 1, 1)


async def test_duplicate_queue_keeps_one_durable_job_and_transaction_usable(monkeypatch):
    monkeypatch.setattr(setup, "validate_source", AsyncMock(return_value=None))
    stream = await setup.connect_source(kind=StreamKind.rss, url="https://fixture.invalid/feed")
    async with async_session() as session:
        await enqueue_stream_poll(stream, session=session)
        assert await session.scalar(text("SELECT 1")) == 1
        await session.commit()
    assert await counts() == (1, 0, 1)


@pytest.mark.parametrize(
    "kind,config", [(StreamKind.rss, {}), (StreamKind.slack, {"channel_ids": []})]
)
async def test_disabled_and_incomplete_sources_do_not_queue_or_dispatch(kind, config):
    from hermione.workers.streams import poll_stream

    stream = await create_stream(
        kind=kind, url="https://fixture.invalid", config=config, enabled=kind == StreamKind.slack
    )
    async with async_session() as session:
        await enqueue_stream_poll(stream, session=session)
        await session.commit()
    with (
        patch("hermione.streams.service.poll_rss_stream", AsyncMock()) as rss,
        patch.object(slack, "poll_slack_stream", AsyncMock()) as slack_poll,
    ):
        await poll_stream(stream_id=str(stream.id))
    rss.assert_not_awaited()
    slack_poll.assert_not_awaited()
    assert await counts() == (1, 0, 0)


async def test_native_worker_claims_initial_job_and_dispatches_without_http_ingestion(monkeypatch):
    import procrastinate

    from hermione.config import settings
    from hermione.workers.streams import poll_stream

    monkeypatch.setattr(setup, "validate_source", AsyncMock(return_value=None))
    stream = await setup.connect_source(
        kind=StreamKind.email, url="imap://fixture", config=CONFIG, secret_value=SECRET
    )
    queue = procrastinate.App(
        connector=procrastinate.PsycopgConnector(
            conninfo=settings.database_url.replace("postgresql+psycopg://", "postgresql://")
        )
    )
    queue.task(name="poll_stream", queue="poll")(poll_stream.func)
    with patch("hermione.streams.service.poll_email_stream", AsyncMock()) as email_poll:
        async with queue.open_async():
            await queue.run_worker_async(
                queues=["poll"], wait=False, concurrency=1, delete_jobs="always"
            )
        email_poll.assert_awaited_once()
        assert email_poll.await_args.args[0].id == stream.id
    assert await counts() == (1, 1, 0)


async def test_slack_activation_is_atomic_queue_boundary(monkeypatch):
    stream = await create_stream(
        kind=StreamKind.slack,
        url="slack:workspace:TTEST",
        config={"channel_ids": []},
        secret_value=SECRET,
        enabled=False,
    )
    assert await counts() == (1, 1, 0)
    monkeypatch.setattr(
        slack,
        "_slack_get",
        AsyncMock(return_value={"channel": {"is_channel": True, "name": "fixture"}}),
    )
    from hermione.workers.streams import poll_stream

    with (
        patch.object(
            poll_stream,
            "configure",
            return_value=SimpleNamespace(defer_async=AsyncMock(side_effect=RuntimeError(SECRET))),
        ),
        pytest.raises(SyncQueueError),
    ):
        await slack.select_slack_channels(stream.id, ["CTEST"])
    async with async_session() as session:
        saved = await session.get(Stream, stream.id)
        assert not saved.enabled and saved.config["channel_ids"] == []
    active = await slack.select_slack_channels(stream.id, ["CTEST"])
    assert active.enabled and active.config["channel_ids"] == ["CTEST"]
    assert await counts() == (1, 1, 1)


@pytest.mark.parametrize(
    "kind,url,config",
    [
        (StreamKind.rss, "https://fixture.invalid/feed", {}),
        (
            StreamKind.github,
            "https://api.github.com/repos/fixture/repo",
            {"repos": ["fixture/repo"]},
        ),
        (
            StreamKind.jira,
            "https://fixture.invalid",
            {
                "site_url": "https://fixture.invalid",
                "project": "TEST",
                "email": "fixture@example.invalid",
            },
        ),
    ],
)
async def test_http_providers_validate_read_only_and_close(kind, url, config, monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        if kind == StreamKind.rss:
            return httpx.Response(
                200, text='<rss version="2.0"><channel><title>Fixture feed</title></channel></rss>'
            )
        return httpx.Response(200, json={})

    factory = httpx.AsyncClient
    clients = []

    def new_client(**kwargs):
        client = factory(transport=httpx.MockTransport(handler), **kwargs)
        clients.append(client)
        return client

    monkeypatch.setattr(setup.httpx, "AsyncClient", new_client)
    monkeypatch.setattr("hermione.ingest.streams.rss._assert_public", Mock())
    stream = await setup.connect_source(
        kind=kind, url=url, config=config, secret_value=None if kind == StreamKind.rss else SECRET
    )
    assert requests and all(r.method == "GET" for r in requests)
    assert all(c.is_closed for c in clients)
    assert await counts() == (1, int(kind != StreamKind.rss), 1)
    assert (await sync_statuses([stream]))[stream.id] == "queued"
    if kind == StreamKind.jira:
        assert requests[-1].url.params["maxResults"] == "0"
        assert requests[-1].url.params["fields"] == "id"


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500])
async def test_provider_errors_never_return_remote_body(status, monkeypatch):
    factory = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(status, text=SECRET))
    monkeypatch.setattr(
        setup.httpx, "AsyncClient", lambda **kwargs: factory(transport=transport, **kwargs)
    )
    with pytest.raises(setup.SourceValidationError) as error:
        await setup.validate_source(
            StreamKind.github, "ignored", {"repos": ["fixture/repo"]}, SECRET
        )
    assert SECRET not in str(error.value)
    assert await counts() == (0, 0, 0)


async def test_invalid_request_never_echoes_credentials(client):
    response = await client.post(
        "/api/streams/email",
        json={"host": "fixture", "username": "fixture", "password": SECRET, "extra": SECRET},
    )
    assert response.status_code == 422
    assert SECRET not in response.text


@pytest.mark.parametrize(
    "kind,config",
    [
        (StreamKind.email, {"host": "fixture.invalid", "username": "fixture"}),
        (StreamKind.github, {"repos": ["fixture/repo"]}),
        (
            StreamKind.jira,
            {
                "site_url": "https://fixture.invalid",
                "project": "TEST",
                "email": "fixture@example.invalid",
            },
        ),
    ],
)
async def test_missing_credentials_never_queue_or_dispatch(kind, config):
    stream = await create_stream(kind=kind, url="https://fixture.invalid", config=config)
    async with async_session() as session:
        await enqueue_stream_poll(stream, session=session)
        await session.commit()
    from hermione.workers.streams import poll_stream

    await poll_stream(stream_id=str(stream.id))
    assert await counts() == (1, 0, 0)


async def test_worker_failure_is_persisted_safely_for_progress_ui(monkeypatch):
    from hermione.workers.streams import poll_stream

    stream = await create_stream(kind=StreamKind.rss, url="https://fixture.invalid")
    monkeypatch.setattr(
        "hermione.streams.service.poll_rss_stream", AsyncMock(side_effect=RuntimeError(SECRET))
    )
    with pytest.raises(RuntimeError, match="Sync failed") as error:
        await poll_stream(stream_id=str(stream.id))
    assert SECRET not in str(error.value)
    async with async_session() as session:
        saved = await session.get(Stream, stream.id)
    assert SECRET not in saved.last_error
    assert (await sync_statuses([saved]))[stream.id] == "failed"


@pytest.mark.parametrize(
    "path,body",
    [
        ("/api/streams", {"kind": "rss", "url": "https://fixture.invalid/feed"}),
        ("/api/streams/github", {"owner_repo": "fixture/repo", "token": SECRET}),
        (
            "/api/streams/jira",
            {
                "site_url": "https://fixture.invalid",
                "project": "TEST",
                "email": "fixture@example.invalid",
                "token": SECRET,
            },
        ),
    ],
)
async def test_other_setup_endpoints_validate_before_persist(client, path, body, monkeypatch):
    factory = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(403, text=SECRET))
    monkeypatch.setattr(
        setup.httpx, "AsyncClient", lambda **kwargs: factory(transport=transport, **kwargs)
    )
    monkeypatch.setattr("hermione.ingest.streams.rss._assert_public", Mock())
    response = await client.post(path, json=body)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "source_validation_failed"
    assert SECRET not in response.text
    assert await counts() == (0, 0, 0)


async def test_http_timeout_closes_stream_and_client(monkeypatch):
    closed = []

    class BlockingBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            await asyncio.sleep(1000)
            yield b""

        async def aclose(self):
            closed.append(True)

    factory = httpx.AsyncClient
    clients = []

    def new_client(**kwargs):
        c = factory(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, stream=BlockingBody())
            ),
            **kwargs,
        )
        clients.append(c)
        return c

    monkeypatch.setattr(setup.httpx, "AsyncClient", new_client)
    monkeypatch.setattr(setup, "VALIDATION_TIMEOUT_SECONDS", 0.01)
    with pytest.raises(setup.SourceValidationError, match="timed out"):
        await setup.validate_source(
            StreamKind.github, "ignored", {"repos": ["fixture/repo"]}, SECRET
        )
    assert closed == [True] and all(c.is_closed for c in clients)


async def test_rss_redirect_checks_new_host_before_request(monkeypatch):
    factory = httpx.AsyncClient
    requests = []

    def handler(request):
        requests.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://127.0.0.1/private"})

    def guard(url):
        if "127.0.0.1" in url:
            raise ValueError(SECRET)

    monkeypatch.setattr("hermione.ingest.streams.rss._assert_public", guard)
    monkeypatch.setattr(
        setup.httpx,
        "AsyncClient",
        lambda **kwargs: factory(transport=httpx.MockTransport(handler), **kwargs),
    )
    with pytest.raises(setup.SourceValidationError) as error:
        await setup.validate_source(StreamKind.rss, "https://fixture.invalid/feed", {}, None)
    assert SECRET not in str(error.value)
    assert requests == ["https://fixture.invalid/feed"]


async def _history_stream(*, success_at=None, last_error=None):
    stream = await create_stream(kind=StreamKind.rss, url="https://history.fixture.invalid/feed")
    async with async_session() as session:
        stream = await session.get(Stream, stream.id)
        stream.last_success_at = success_at
        stream.last_error = last_error
        await session.commit()
        return stream


async def _history_job(stream):
    """Create through the real native deferrer, preserving queueing-lock behavior."""
    async with async_session() as session:
        await enqueue_stream_poll(stream, session=session)
        job_id = await session.scalar(
            text(
                "SELECT id FROM procrastinate_jobs WHERE queueing_lock = :lock AND status = 'todo'"
            ),
            {"lock": f"poll:{stream.id}"},
        )
        await session.commit()
        return job_id


async def _history_transition(job_id, status, *, at=None):
    """Use native status triggers, then set deterministic event times for history tests."""
    async with async_session() as session:
        await session.execute(
            text(
                "UPDATE procrastinate_jobs SET status = CAST(:status AS procrastinate_job_status) "
                "WHERE id = :id"
            ),
            {"id": job_id, "status": status},
        )
        if at is not None:
            result = await session.execute(
                text(
                    "UPDATE procrastinate_events SET at = :at "
                    "WHERE job_id = :id AND type::text = :status"
                ),
                {"id": job_id, "status": status, "at": at},
            )
            assert result.rowcount == 1
        await session.commit()


@pytest.mark.parametrize("same_job", [False, True], ids=["new-poll", "same-job-retry"])
@pytest.mark.parametrize(
    "delete_success", [False, True], ids=["retained-success", "deleted-success"]
)
async def test_sync_history_success_recovers_after_failure(same_job, delete_success):
    from datetime import UTC, datetime, timedelta

    failed_at = datetime.now(UTC) - timedelta(minutes=2)
    succeeded_at = failed_at + timedelta(minutes=1)
    stream = await _history_stream()
    failed_id = await _history_job(stream)
    await _history_transition(failed_id, "doing")
    await _history_transition(failed_id, "failed", at=failed_at)
    assert (await sync_statuses([stream]))[stream.id] == "failed"

    if same_job:
        await _history_transition(failed_id, "todo")
        success_id = failed_id
    else:
        success_id = await _history_job(stream)
    await _history_transition(success_id, "doing")
    await _history_transition(success_id, "succeeded", at=succeeded_at)
    # Match the poller's durable outcome even when its successful job is cleaned.
    async with async_session() as session:
        stream = await session.get(Stream, stream.id)
        stream.last_error = None
        stream.last_success_at = succeeded_at
        if delete_success:
            await session.execute(
                text("DELETE FROM procrastinate_jobs WHERE id = :id"), {"id": success_id}
            )
        await session.commit()
    assert (await sync_statuses([stream]))[stream.id] == "completed"


async def test_sync_history_retained_native_success_supersedes_old_failure():
    from datetime import UTC, datetime, timedelta

    failed_at = datetime.now(UTC) - timedelta(minutes=2)
    stream = await _history_stream()
    old_job = await _history_job(stream)
    await _history_transition(old_job, "doing")
    await _history_transition(old_job, "failed", at=failed_at)
    new_job = await _history_job(stream)
    await _history_transition(new_job, "doing")
    await _history_transition(new_job, "succeeded", at=failed_at + timedelta(minutes=1))
    # Native success also works without relying on a source timestamp fallback.
    assert stream.last_success_at is None
    assert (await sync_statuses([stream]))[stream.id] == "completed"


@pytest.mark.parametrize("active,expected", [("todo", "queued"), ("doing", "running")])
async def test_sync_history_active_poll_takes_priority_over_old_failure(active, expected):
    from datetime import UTC, datetime

    stream = await _history_stream(last_error="Previous poll failed")
    old_job = await _history_job(stream)
    await _history_transition(old_job, "doing")
    await _history_transition(old_job, "failed", at=datetime.now(UTC))
    new_job = await _history_job(stream)
    if active == "doing":
        await _history_transition(new_job, "doing")
        # A queued follow-up with a larger ID must not obscure the running poll.
        await _history_job(stream)
    assert (await sync_statuses([stream]))[stream.id] == expected


@pytest.mark.parametrize("delete_success", [False, True])
async def test_sync_history_new_failure_after_success_is_visible(delete_success):
    from datetime import UTC, datetime, timedelta

    succeeded_at = datetime.now(UTC) - timedelta(minutes=2)
    stream = await _history_stream(success_at=succeeded_at)
    success_id = await _history_job(stream)
    await _history_transition(success_id, "doing")
    await _history_transition(success_id, "succeeded", at=succeeded_at)
    if delete_success:
        async with async_session() as session:
            await session.execute(
                text("DELETE FROM procrastinate_jobs WHERE id = :id"), {"id": success_id}
            )
            await session.commit()
    failure_id = await _history_job(stream)
    await _history_transition(failure_id, "doing")
    await _history_transition(failure_id, "failed", at=succeeded_at + timedelta(minutes=1))
    assert stream.last_error is None  # isolate the native failure-time rule
    assert (await sync_statuses([stream]))[stream.id] == "failed"


async def test_sync_history_execution_times_override_job_id_order():
    from datetime import UTC, datetime, timedelta

    succeeded_at = datetime.now(UTC) - timedelta(minutes=2)
    stream = await _history_stream(success_at=succeeded_at)
    older_id = await _history_job(stream)
    await _history_transition(older_id, "doing")
    newer_id = await _history_job(stream)
    await _history_transition(newer_id, "doing")
    await _history_transition(newer_id, "succeeded", at=succeeded_at)
    await _history_transition(older_id, "failed", at=succeeded_at + timedelta(minutes=1))
    assert older_id < newer_id
    assert (await sync_statuses([stream]))[stream.id] == "failed"


async def test_sync_history_uses_current_success_after_source_listing_snapshot():
    from datetime import UTC, datetime, timedelta

    failed_at = datetime.now(UTC) - timedelta(minutes=2)
    listed_stream = await _history_stream(last_error="Old failure")
    old_job = await _history_job(listed_stream)
    await _history_transition(old_job, "doing")
    await _history_transition(old_job, "failed", at=failed_at)
    successful_job = await _history_job(listed_stream)
    await _history_transition(successful_job, "doing")
    # Simulate the worker committing its source outcome and deleting its job
    # between get_streams() and sync_statuses() in the HTTP listing request.
    async with async_session() as session:
        current = await session.get(Stream, listed_stream.id)
        current.last_error = None
        current.last_success_at = failed_at + timedelta(minutes=1)
        await session.execute(
            text("DELETE FROM procrastinate_jobs WHERE id = :id"), {"id": successful_job}
        )
        await session.commit()
    assert listed_stream.last_error == "Old failure" and listed_stream.last_success_at is None
    assert (await sync_statuses([listed_stream]))[listed_stream.id] == "completed"
