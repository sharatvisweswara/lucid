"""Readiness failures, bounded probes, native worker heartbeat and HTTP separation."""

import asyncio
import json
import os
import subprocess
import sys
import time

import httpx
import procrastinate
import psycopg
import pytest
from pydantic import ValidationError
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import lucid.health as health
from lucid.config import Settings, settings


def configured(**kwargs):
    return Settings(_env_file=None, database_url=settings.database_url, **kwargs)


@pytest.fixture
async def health_db():
    conninfo = (
        make_url(settings.database_url)
        .set(drivername="postgresql")
        .render_as_string(hide_password=False)
    )
    async with await psycopg.AsyncConnection.connect(conninfo, autocommit=True) as conn:
        if not (await (await conn.execute("SELECT to_regclass('procrastinate_jobs')")).fetchone())[
            0
        ]:
            from procrastinate.schema import SchemaManager

            await conn.execute(SchemaManager.get_schema(), prepare=False)
        await conn.execute("TRUNCATE procrastinate_jobs, procrastinate_workers CASCADE")
        await conn.execute("CREATE TABLE IF NOT EXISTS alembic_version (version_num varchar(32))")
        await conn.execute("TRUNCATE alembic_version")
        for head in health.schema_heads():
            await conn.execute("INSERT INTO alembic_version VALUES (%s)", (head,))
        yield conn
        await conn.execute("TRUNCATE procrastinate_jobs, procrastinate_workers CASCADE")
        await conn.execute("DROP TABLE alembic_version")


def models_double(monkeypatch, handler=None):
    original = httpx.AsyncClient
    requests = []

    async def respond(request):
        requests.append(request)
        if handler:
            return await handler(request)
        return httpx.Response(
            200, json={"data": [{"id": "nomic-embed-text:latest"}, {"id": "llama3.2:3b"}]}
        )

    monkeypatch.setattr(
        health.httpx,
        "AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs),
    )
    return requests


async def test_absent_database_is_bounded_and_redacted():
    config = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://secret-user:secret-pass@127.0.0.1:1/secret-db",
    )
    start = time.monotonic()
    report = await health.database_components(config)
    assert time.monotonic() - start < 3
    assert report["database"]["code"] == "database_unavailable"
    assert report["schema"]["status"] == "blocked"
    assert "secret-" not in json.dumps(report)


async def test_malformed_database_is_safe():
    config = Settings(_env_file=None, database_url="secret-malformed")
    report = await health.database_components(config)
    assert report["database"]["status"] == "error"
    assert "secret-malformed" not in json.dumps(report)


async def test_missing_schema_does_not_masquerade_as_dead_database():
    report = await health.database_components(configured())
    assert report["database"]["status"] == "ok"
    assert report["schema"]["code"] == "schema_unavailable"


async def test_wrong_schema_and_missing_queue(health_db):
    await health_db.execute("UPDATE alembic_version SET version_num = 'old'")
    report = await health.database_components(configured())
    assert report["schema"]["code"] == "schema_mismatch"
    await health_db.execute(
        "UPDATE alembic_version SET version_num = %s", (next(iter(health.schema_heads())),)
    )
    await health_db.execute("ALTER TABLE procrastinate_workers RENAME TO d2_hidden_workers")
    try:
        report = await health.database_components(configured())
        assert report["schema"]["status"] == "ok"
        assert report["queue"]["code"] == "queue_unavailable"
        assert report["worker"]["status"] == "blocked"
    finally:
        await health_db.execute("ALTER TABLE d2_hidden_workers RENAME TO procrastinate_workers")


async def test_stopped_stale_and_restarted_worker(health_db, monkeypatch):
    models_double(monkeypatch)
    config = configured()
    report = await health.HealthReporter(config).report()
    assert not report["ready"]
    assert report["library_available"]
    assert report["components"]["worker"]["code"] == "worker_missing_or_stale"
    assert report["components"]["decision_model"]["status"] == "disabled"
    await health_db.execute(
        "INSERT INTO procrastinate_workers (last_heartbeat) VALUES (now() - interval '1 hour')"
    )
    report = await health.HealthReporter(config).report()
    assert not report["ready"]
    assert report["components"]["worker"]["newest_heartbeat_age_seconds"] >= 3599
    await health_db.execute("UPDATE procrastinate_workers SET last_heartbeat = now()")
    report = await health.HealthReporter(config).report()
    assert report["ready"]
    assert report["components"]["worker"]["live_workers"] == 1


@pytest.mark.parametrize("has_decider", [False, True])
async def test_shadow_configuration_does_not_probe_or_gate_readiness(monkeypatch, has_decider):
    async def database(_settings):
        return {
            name: health.component("ok", "fixture", "Available.")
            for name in ("database", "schema", "queue", "worker")
        }

    async def models(_settings):
        return {
            name: health.component("ok", "fixture", "Available.")
            for name in ("embedding", "generation", "chat")
        }

    monkeypatch.setattr(health, "database_components", database)
    monkeypatch.setattr(health, "model_components", models)
    deciders = [
        {
            "id": "local",
            "kind": "ollama",
            "model": "fixture-not-installed",
            "revision": "fixture-revision",
            "base_url": "http://127.0.0.1:1",
        }
    ]
    config = configured(decision_shadow_enabled=True, decision_shadow_deciders=deciders)
    if not has_decider:
        # Startup validation rejects empty enabled config. Defend against later
        # in-process mutation without misreporting a tested/ready model.
        config.decision_shadow_deciders = []
    report = await health.HealthReporter(config).report()
    assert report["ready"]
    shadow = report["components"]["decision_model"]
    assert shadow["code"] == ("shadow_configured" if has_decider else "shadow_no_deciders")
    assert shadow["configured_deciders"] == int(has_decider)
    assert shadow["inference_probed"] is False
    assert shadow["affects_admission"] is False
    assert "fixture-not-installed" not in json.dumps(shadow)


async def test_lag_ignores_future_jobs_and_reports_orphans(health_db):
    await health_db.execute("INSERT INTO procrastinate_workers DEFAULT VALUES")
    # Scheduling in the future must not be reported as queue delay.
    await health_db.execute(
        "INSERT INTO procrastinate_jobs (queue_name, task_name, scheduled_at) "
        "VALUES ('default', 'fixture', now() + interval '1 day')"
    )
    report = await health.database_components(configured())
    assert report["queue"]["queued_jobs"] == 1
    assert report["queue"]["due_jobs"] == 0
    assert report["queue"]["oldest_due_age_seconds"] == 0
    await health_db.execute(
        "INSERT INTO procrastinate_jobs (queue_name, task_name, scheduled_at) "
        "VALUES ('default', 'fixture', now() - interval '20 minutes')"
    )
    await health_db.execute(
        "INSERT INTO procrastinate_jobs (queue_name, task_name, status) "
        "VALUES ('default', 'fixture', 'doing')"
    )
    report = await health.database_components(configured())
    assert report["queue"]["status"] == "warning"
    assert report["queue"]["due_jobs"] == 1
    assert report["queue"]["orphaned_running_jobs"] == 1
    assert report["queue"]["oldest_due_age_seconds"] >= 1199
    # Unscheduled jobs use their actual deferred event, rather than zero lag.
    await health_db.execute(
        "INSERT INTO procrastinate_jobs (queue_name, task_name) VALUES ('default', 'fixture')"
    )
    await health_db.execute(
        "UPDATE procrastinate_events SET at = now() - interval '1 hour' WHERE type = 'deferred'"
    )
    report = await health.database_components(configured())
    assert report["queue"]["oldest_due_age_seconds"] >= 3599


async def test_optional_sources_do_not_fail_readiness(health_db, monkeypatch):
    models_double(monkeypatch)
    await health_db.execute("INSERT INTO procrastinate_workers DEFAULT VALUES")
    await health_db.execute(
        "INSERT INTO streams (id, kind, mode, url, enabled, "
        "poll_interval_seconds, consecutive_failures, last_error) VALUES "
        "(gen_random_uuid(), 'rss', 'capture', 'private-source', true, "
        "3600, 5, 'secret-content')"
    )
    report = await health.HealthReporter(configured()).report()
    assert report["ready"]
    assert report["components"]["sources"]["status"] == "warning"
    assert "secret-content" not in json.dumps(report)
    assert "private-source" not in json.dumps(report)
    await health_db.execute("UPDATE streams SET enabled = false")
    report = await health.HealthReporter(configured()).report()
    assert report["components"]["sources"]["status"] == "ok"


async def test_model_grouping_and_no_optional_cloud_call(monkeypatch):
    seen = models_double(monkeypatch)
    report = await health.model_components(configured())
    assert all(value["status"] == "ok" for value in report.values())
    assert len(seen) == 1
    assert seen[0].method == "GET" and seen[0].url.path == "/v1/models"
    assert seen[0].url.host == "127.0.0.1"


async def test_models_concurrent_bounded_and_redacted(monkeypatch):
    monkeypatch.setattr(health, "PROBE_SECONDS", 0.06)

    async def handler(request):
        await asyncio.sleep(10)
        raise AssertionError("secret-body")

    seen = models_double(monkeypatch, handler)
    start = time.monotonic()
    report = await health.model_components(
        configured(
            embedding_base_url="http://embedding.test/v1",
            llm_ollama_base_url="http://generation.test/v1",
            chat_llm_base_url="http://chat.test/v1",
            embedding_api_key="secret-key",
        )
    )
    assert time.monotonic() - start < 0.16
    assert len(seen) == 3
    assert all(value["code"] == "model_endpoint_unavailable" for value in report.values())
    assert "secret" not in json.dumps(report)


@pytest.mark.parametrize("kind", ["missing", "unauthorized", "invalid", "oversize", "redirect"])
async def test_model_endpoint_failures_are_safe(monkeypatch, kind):
    async def handler(request):
        if kind == "missing":
            return httpx.Response(200, json={"data": []})
        if kind == "unauthorized":
            return httpx.Response(401, text="secret-token")
        if kind == "redirect":
            return httpx.Response(302, headers={"Location": "http://secret.test"})
        if kind == "oversize":
            return httpx.Response(200, content=b"s" * (health.MAX_MODEL_BYTES + 1))
        return httpx.Response(200, json={"data": ["secret-malformed"]})

    seen = models_double(monkeypatch, handler)
    report = await health.model_components(configured())
    assert all(value["status"] == "error" for value in report.values())
    assert report["embedding"]["code"] == (
        "model_missing" if kind == "missing" else "model_endpoint_unavailable"
    )
    assert "secret" not in json.dumps(report)
    assert len(seen) == 1


async def test_invalid_model_config_never_contacts_unsafe_url(monkeypatch):
    seen = models_double(monkeypatch)
    report = await health.model_components(
        configured(
            embedding_base_url="http://user:secret@fixture.test/v1",
            llm_ollama_model="",
        )
    )
    assert all(value["code"] == "model_configuration_invalid" for value in report.values())
    assert not seen


async def test_single_flight_cache_and_disconnect(monkeypatch):
    calls = 0

    async def database(config):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return {
            name: health.component("ok", "fixture", "Safe")
            for name in ("database", "schema", "queue", "worker", "sources")
        }

    monkeypatch.setattr(health, "database_components", database)
    models_double(monkeypatch)
    reporter = health.HealthReporter(configured())
    abandoned = asyncio.create_task(reporter.report())
    continuing = asyncio.create_task(reporter.report())
    await asyncio.sleep(0.01)
    abandoned.cancel()
    with pytest.raises(asyncio.CancelledError):
        await abandoned
    first = await continuing
    assert first["ready"]
    assert (await reporter.report()) is first
    assert calls == 1
    reporter._expires = 0
    await reporter.report()
    assert calls == 2


async def test_http_liveness_bootstrap_and_library_do_not_wait_for_models(health_db, monkeypatch):
    from lucid.api.app import create_app

    async def handler(request):
        await asyncio.sleep(0.3)
        return httpx.Response(200, json={"data": []})

    # Save a real client before replacing the model client's transport factory.
    application = create_app()
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="http://test"
    )
    models_double(monkeypatch, handler)
    async with client:
        pending = asyncio.create_task(client.get("/api/health/ready"))
        start = time.monotonic()
        live, bootstrap, library = await asyncio.gather(
            client.get("/api/health/live"),
            client.get("/api/bootstrap"),
            client.get("/api/library"),
        )
        assert time.monotonic() - start < 0.25
        assert live.json() == {"status": "alive"}
        assert bootstrap.status_code == library.status_code == 200
        assert not pending.done()
        response = await pending
        assert response.status_code == 503
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["library_available"]
        assert response.json()["components"]["embedding"]["code"] == "model_missing"


async def test_api_lifespan_starts_without_database(monkeypatch):
    import lucid.workers
    from lucid.api.app import create_app

    queue = procrastinate.App(
        connector=procrastinate.PsycopgConnector(
            conninfo="postgresql://unused:unused@127.0.0.1:1/absent",
            min_size=0,
            max_size=4,
        )
    )
    monkeypatch.setattr(lucid.workers, "app", queue)
    application = create_app()
    async with (
        asyncio.timeout(0.5),
        application.router.lifespan_context(application),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=application), base_url="http://test"
        ) as client,
    ):
        assert (await client.get("/api/health/live")).status_code == 200
        assert (await client.get("/api/bootstrap")).status_code == 200


async def test_health_remains_available_when_application_pool_is_full(health_db, monkeypatch):
    import lucid.db

    await health_db.execute("INSERT INTO procrastinate_workers DEFAULT VALUES")
    models_double(monkeypatch)
    pool = create_async_engine(settings.database_url, pool_size=1, max_overflow=0)
    monkeypatch.setattr(lucid.db, "engine", pool)
    monkeypatch.setattr(lucid.db, "_factory", async_sessionmaker(pool))
    try:
        async with pool.connect(), asyncio.timeout(0.5):
            # The only application connection is occupied by unrelated work.
            report = await health.HealthReporter(configured()).report()
            assert report["ready"]
    finally:
        await pool.dispose()


def test_invalid_heartbeat_window_fails_structurally():
    with pytest.raises(ValidationError, match="WORKER_STALE_SECONDS"):
        configured(worker_heartbeat_seconds=20, worker_stale_seconds=30)


def test_deployment_entrypoint_explains_heartbeat_window(tmp_path):
    env = dict(
        os.environ,
        PYTHONPATH="src",
        LUCID_ENV_FILE=str(tmp_path / "absent.env"),
        WORKER_HEARTBEAT_SECONDS="20",
        WORKER_STALE_SECONDS="30",
        LUCID_ENCRYPTION_KEY="secret-invalid-key-must-not-be-printed",
    )
    result = subprocess.run(
        [sys.executable, "scripts/docker/check_config.py"],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode == 1
    assert "WORKER_STALE_SECONDS must be at least 3x WORKER_HEARTBEAT_SECONDS" in result.stdout
    assert "secret-invalid" not in result.stdout + result.stderr
    assert "Traceback" not in result.stderr


async def test_interactive_chat_health_requires_its_registered_worker(health_db):
    identifier = (
        await (await health_db.execute("SELECT procrastinate_register_worker_v1()")).fetchone()
    )[0]
    report = await health.database_components(configured())
    assert report["interactive_chat_worker"]["code"] == "worker_missing_or_stale"
    await health_db.execute(
        "SELECT set_config('application_name',%s,false)", (f"lucid-interactive-chat:{identifier}",)
    )
    report = await health.database_components(configured())
    assert report["interactive_chat_worker"]["code"] == "heartbeat_fresh"
    await health_db.execute(
        "UPDATE procrastinate_workers SET last_heartbeat=now()-interval '1 day' WHERE id=%s",
        (identifier,),
    )
    assert (await health.database_components(configured()))["interactive_chat_worker"][
        "code"
    ] == "worker_missing_or_stale"
