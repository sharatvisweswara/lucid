"""Plaid bank lifecycle with isolated PostgreSQL, mocked transport and synthetic models."""

import json
import os
from decimal import Decimal
from unittest.mock import AsyncMock, patch
from uuid import UUID

import httpx
import procrastinate
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import func, select, text

from lucid.api.app import app
from lucid.config import settings
from lucid.db import async_session
from lucid.ingest.streams import plaid, plaid_client
from lucid.llm import SummaryResult
from lucid.models.knowledge import Document, EncryptedSecret, PlaidSetup, SourceObservation, Stream
from lucid.secrets import reveal_encrypted_secret
from lucid.workers.streams import poll_stream

BASE = "/api/streams/plaid"
TOKEN = "fixture-access-token"
ACCOUNT = "account-checking"
ITEM = "fixture-item"


def account(key=ACCOUNT):
    return {
        "account_id": key,
        "name": "Checking",
        "type": "depository",
        "subtype": "checking",
        "mask": "0000",
        "balances": {"current": 51.75, "available": 30, "iso_currency_code": "USD"},
        "account_number": "never-store-fixture",
    }


def transaction(**updates):
    return {
        "transaction_id": "txn-pending",
        "account_id": ACCOUNT,
        "amount": 12.34,
        "pending": True,
        "date": "2026-11-01",
        "name": "Book",
        "original_description": "Book #123",
        "merchant_name": "Fixture Merchant",
        "iso_currency_code": "USD",
        **updates,
    }


def page(**updates):
    return {
        "added": [],
        "modified": [],
        "removed": [],
        "has_more": False,
        "next_cursor": "next",
        "transactions_update_status": "HISTORICAL_UPDATE_COMPLETE",
        **updates,
    }


@pytest.fixture
def bank(monkeypatch):
    monkeypatch.setenv("LUCID_ENCRYPTION_KEY", Fernet.generate_key().decode())
    for key, val in {
        "plaid_environment": "sandbox",
        "plaid_client_id": "fixture-client",
        "plaid_secret": "fixture-operator-secret",
        "plaid_redirect_uri": "",
        "understanding_enabled": False,
        "associations_enabled": False,
    }.items():
        monkeypatch.setattr(settings, key, val)
    calls, replies = [], {}

    def handler(request):
        assert (
            request.url.host == f"{settings.plaid_environment}.plaid.com"
            and request.method == "POST"
        )
        path, body = request.url.path, json.loads(request.content)
        calls.append((path, body))
        if path in replies:
            return replies[path](body)
        return httpx.Response(
            200,
            json={
                "/link/token/create": {"link_token": "link-fixture"},
                "/item/public_token/exchange": {"item_id": ITEM, "access_token": TOKEN},
                "/accounts/get": {
                    "accounts": [account(), account("savings")],
                    "item": {"item_id": ITEM},
                },
                "/transactions/sync": page(added=[transaction()]),
            }[path],
        )

    original = httpx.AsyncClient

    class FixtureClient(original):
        def __init__(self, **kwargs):
            super().__init__(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(plaid_client.httpx, "AsyncClient", FixtureClient)
    with (
        patch("lucid.ingest.service.embed_texts", new_callable=AsyncMock) as embed,
        patch(
            "lucid.ingest.service.summarize",
            new_callable=AsyncMock,
            return_value=SummaryResult(summary="A fixture transaction.", abstract=None),
        ),
        patch("lucid.ingest.service.derive_title", new_callable=AsyncMock, return_value=None),
        patch("lucid.ingest.service.extract_entities", new_callable=AsyncMock, return_value=[]),
    ):
        embed.side_effect = lambda values: [[0.1] * 768 for _ in values]
        yield calls, replies


@pytest.fixture
async def client():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        yield http


async def start(client, stream_id=None):
    result = await client.post(BASE + "/connect", json={"stream_id": stream_id})
    assert result.status_code == 200, result.text
    setup = result.json()
    cap = {"capability": setup["url"].split("#")[1]}
    result = await client.post(BASE + "/browser/config", json=cap)
    assert result.json() == {"link_token": "link-fixture"}
    return setup["id"], cap


async def complete(client, cap):
    return await client.post(
        BASE + "/browser/complete", json={**cap, "public_token": "public-fixture"}
    )


async def activate(client, sid, accounts=None):
    return await client.post(
        f"{BASE}/connect/{sid}/activate", json={"account_ids": accounts or [ACCOUNT]}
    )


async def connect(client):
    sid, cap = await start(client)
    assert (await complete(client, cap)).is_success
    result = await activate(client, sid)
    assert result.is_success, result.text
    return result.json()["id"]


async def test_native_poll_and_update_mode_preserve_scoped_cursor_and_secret(client, bank):
    calls, _ = bank
    sid = await connect(client)
    async with async_session() as session:
        stream = await session.get(Stream, UUID(sid))
        assert await reveal_encrypted_secret(stream.secret_id) == TOKEN
        assert stream.config["account_ids"] == [ACCOUNT]
        assert await session.scalar(text("SELECT args FROM procrastinate_jobs")) == {
            "stream_id": sid
        }
    queue = procrastinate.App(
        connector=procrastinate.PsycopgConnector(
            conninfo=os.environ["TEST_DATABASE_URL"].replace(
                "postgresql+psycopg://", "postgresql://"
            )
        )
    )
    queue.task(name="poll_stream", queue="poll")(poll_stream.func)
    async with queue.open_async():
        await queue.run_worker_async(
            queues=["poll"], wait=False, concurrency=1, delete_jobs="always"
        )
    result = await client.get("/api/streams")
    assert TOKEN not in result.text and "never-store-fixture" not in result.text
    scope = result.json()[0]["sync_coverage"]
    assert scope["accounts"][0]["ledger_balance"] == "51.75" and not scope["scan_in_progress"]
    assert scope["accounts"][0]["update_status"] == "HISTORICAL_UPDATE_COMPLETE"
    sid2, cap = await start(client, sid)
    assert (await client.post(BASE + "/browser/complete", json=cap)).is_success
    assert (await activate(client, sid2)).json()["id"] == sid
    assert sum(path == "/item/public_token/exchange" for path, _ in calls) == 1
    link = [body for path, body in calls if path == "/link/token/create"][-1]
    assert link["access_token"] == TOKEN and "products" not in link
    async with async_session() as session:
        stream = await session.get(Stream, UUID(sid))
        assert stream.cursor["accounts"][ACCOUNT]["cursor"] == "next"
        assert await session.scalar(select(func.count()).select_from(EncryptedSecret)) == 1
        assert all(
            not row.token_ciphertext for row in (await session.scalars(select(PlaidSetup))).all()
        )


async def test_partial_setup_recovers_after_account_or_queue_failure_without_new_item(
    client, bank, monkeypatch
):
    from lucid.streams import plaid_setup
    from lucid.streams.queue import SyncQueueError

    calls, replies = bank
    sid, cap = await start(client)
    replies["/accounts/get"] = lambda _: httpx.Response(503, json={"error_message": TOKEN})
    result = await complete(client, cap)
    assert result.status_code == 400 and TOKEN not in result.text
    async with async_session() as session:
        row = await session.get(PlaidSetup, sid)
        assert row.status == "discovering" and TOKEN not in row.token_ciphertext
    del replies["/accounts/get"]
    reopened = (await client.post(BASE + "/connect", json={})).json()
    assert reopened["id"] == sid
    assert (await complete(client, cap)).status_code == 409
    cap = {"capability": reopened["url"].split("#")[1]}
    assert (await client.post(BASE + "/browser/config", json=cap)).json()[
        "status"
    ] == "select_accounts"
    assert (await activate(client, sid, ["unrelated"])).status_code == 400
    with monkeypatch.context() as m:
        m.setattr(
            plaid_setup,
            "enqueue_stream_poll",
            AsyncMock(side_effect=SyncQueueError("Unavailable")),
        )
        assert (await activate(client, sid)).status_code == 503
    first = await activate(client, sid)
    assert first.is_success and (await activate(client, sid)).json()["id"] == first.json()["id"]
    assert sum(path == "/item/public_token/exchange" for path, _ in calls) == 1


async def test_modified_removed_and_repeat_keep_stable_document_and_lineage(client, bank):
    _, replies = bank
    sid = await connect(client)
    async with async_session() as s:
        stream = await s.get(Stream, UUID(sid))
    await plaid.poll_plaid_stream(stream)
    async with async_session() as s:
        doc = (await s.scalars(select(Document))).one()
        original = doc.id
        obs = (
            await s.scalars(
                select(SourceObservation).where(SourceObservation.record_type == "transaction")
            )
        ).one()
        assert obs.payload["account_holder_amount"] == "-12.34"
        assert obs.payload["description"] != obs.payload["merchant"]
    replies["/transactions/sync"] = lambda _: httpx.Response(
        200, json=page(modified=[transaction(amount=-0.12)], next_cursor="v2")
    )
    await plaid.poll_plaid_stream(stream)
    replies["/transactions/sync"] = lambda _: httpx.Response(
        200,
        json=page(
            added=[
                transaction(
                    pending=False, transaction_id="posted", pending_transaction_id="txn-pending"
                )
            ],
            removed=[{"transaction_id": "txn-pending"}],
            next_cursor="v3",
        ),
    )
    await plaid.poll_plaid_stream(stream)
    replies["/transactions/sync"] = lambda _: httpx.Response(200, json=page(next_cursor="v3"))
    await plaid.poll_plaid_stream(stream)
    async with async_session() as s:
        docs = (await s.scalars(select(Document))).all()
        assert len(docs) == 2
        assert (await s.get(Document, original)).source_meta["status"] == "removed"
        obs = (
            await s.scalars(
                select(SourceObservation)
                .where(SourceObservation.record_type == "transaction")
                .order_by(SourceObservation.id)
            )
        ).all()
        assert len(obs) == 4
        assert obs[1].payload["account_holder_amount"] == "0.12"
        assert obs[2].payload["pending_transaction_id"] == "txn-pending"
        assert obs[3].document_id == original


async def test_mutation_replays_entire_batch_from_original_cursor(bank):
    _, replies = bank
    results = iter(
        [
            httpx.Response(
                200, json=page(added=[transaction()], has_more=True, next_cursor="page2")
            ),
            httpx.Response(
                400, json={"error_code": "TRANSACTIONS_SYNC_MUTATION_DURING_PAGINATION"}
            ),
            httpx.Response(200, json=page(added=[transaction(transaction_id="replay")])),
        ]
    )
    visited = []

    def next_page(body):
        visited.append(body["cursor"])
        assert body["options"] == {"account_id": ACCOUNT, "include_original_description": True}
        return next(results)

    replies["/transactions/sync"] = next_page
    changes, _, _ = await plaid_client.sync_batch(TOKEN, ACCOUNT, "initial")
    assert [change.facts["transaction_id"] for change in changes] == ["replay"]
    assert visited == ["initial", "page2", "initial"]


async def test_foreign_scope_refused_and_failed_followup_does_not_advance(client, bank):
    _, replies = bank
    sid = await connect(client)
    async with async_session() as s:
        stream = await s.get(Stream, UUID(sid))
    await plaid.poll_plaid_stream(stream)
    replies["/transactions/sync"] = lambda _: httpx.Response(
        200, json=page(added=[transaction(account_id="unselected")], next_cursor="bad")
    )
    await plaid.poll_plaid_stream(stream)
    async with async_session() as s:
        stream = await s.get(Stream, UUID(sid))
        assert stream.cursor["accounts"][ACCOUNT]["cursor"] == "next" and stream.last_error
        assert await s.scalar(select(func.count()).select_from(Document)) == 1


async def test_uncertain_exchange_fenced_and_missing_config_or_capability_is_safe(
    client, bank, monkeypatch
):
    calls, replies = bank
    sid, cap = await start(client)
    replies["/item/public_token/exchange"] = lambda _: httpx.Response(
        500, json={"error_message": TOKEN}
    )
    assert (await complete(client, cap)).status_code == 409
    assert (await complete(client, cap)).status_code == 409
    assert sum(path == "/item/public_token/exchange" for path, _ in calls) == 1
    assert (await client.get(f"{BASE}/connect/{sid}")).json()["status"] == "failed"
    assert (
        await client.post(BASE + "/browser/config", json={"capability": "x" * 44})
    ).status_code == 409
    assert (await client.delete(f"{BASE}/connect/{sid}")).status_code == 204
    monkeypatch.setattr(settings, "plaid_secret", "")
    assert (await client.get(BASE + "/config")).json() == {
        "configured": False,
        "environment": "sandbox",
    }
    assert (await client.post(BASE + "/connect", json={})).status_code == 503


def test_currency_and_precise_sign_stay_distinct_from_merchant():
    facts = plaid_client.transaction(
        transaction(
            amount=Decimal("0.0100"), iso_currency_code=None, unofficial_currency_code="XYZ"
        ),
        ACCOUNT,
    )
    assert facts["account_holder_amount"] == "-0.0100" and facts["currency"] is None
    assert facts["unofficial_currency"] == "XYZ"


def test_retirement_migration_preserves_other_secret_and_historical_source():
    import uuid

    import psycopg
    from alembic import command

    from tests.test_entity_merge_migration import _alembic_database, _migration_database

    with _migration_database() as (url, sync_url), _alembic_database(url) as config:
        command.upgrade(config, "d6f9a2c5e8b1")
        legacy, other, legacy_secret, other_secret = [uuid.uuid4() for _ in range(4)]
        with psycopg.connect(sync_url) as conn:
            for sid, kind, secret in [
                (legacy, "teller", legacy_secret),
                (other, "privacy", other_secret),
            ]:
                conn.execute(
                    "INSERT INTO encrypted_secrets(id,ciphertext) VALUES(%s,'fixture')", (secret,)
                )
                conn.execute(
                    """INSERT INTO streams(id, kind, mode, url, enabled, poll_interval_seconds,
                    consecutive_failures, secret_id) VALUES (%s,%s,'capture',%s,true,3600,0,%s)""",
                    (sid, kind, kind + ":fixture", secret),
                )
        command.upgrade(config, "head")
        with psycopg.connect(sync_url) as conn:
            assert conn.execute(
                "SELECT kind,enabled,secret_id FROM streams WHERE id=%s", (legacy,)
            ).fetchone() == ("teller", False, None)
            assert conn.execute(
                "SELECT enabled,secret_id FROM streams WHERE id=%s", (other,)
            ).fetchone() == (True, other_secret)
            assert conn.execute("SELECT id FROM encrypted_secrets").fetchall() == [(other_secret,)]


async def test_oauth_handoff_origin_is_bound_and_link_sdk_has_page_nonce(
    client, bank, monkeypatch
):
    import re

    first = await client.get(BASE + "/browser/enroll")
    again = await client.get(BASE + "/browser/enroll")
    nonce = re.search("nonce='([^']+)'", first.text).group(1)
    assert nonce not in again.text
    assert f"'nonce-{nonce}'" in first.headers["content-security-policy"]
    assert first.headers["referrer-policy"] == "no-referrer"
    assert first.headers["cache-control"] == "no-store"
    assert "sdk.nonce = nonce" in (await client.get(BASE + "/browser/app.js")).text
    monkeypatch.setattr(
        settings, "plaid_redirect_uri", "https://other.example" + BASE + "/browser/enroll"
    )
    record = (await client.post(BASE + "/connect", json={})).json()
    cap = {"capability": record["url"].split("#")[1]}
    assert (await client.post(BASE + "/browser/config", json=cap)).status_code == 503
    assert bank[0] == []


async def test_not_ready_then_expired_auth_shows_correct_status(client, bank):
    _, replies = bank
    sid = await connect(client)
    async with async_session() as session:
        stream = await session.get(Stream, UUID(sid))
    replies["/transactions/sync"] = lambda _: httpx.Response(
        400, json={"error_code": "PRODUCT_NOT_READY"}
    )
    await plaid.poll_plaid_stream(stream)
    result = (await client.get("/api/streams")).json()[0]
    assert result["enabled"] and result["sync_coverage"]["scan_in_progress"]
    assert result["sync_coverage"]["accounts"][0]["update_status"] == "NOT_READY"
    replies["/transactions/sync"] = lambda _: httpx.Response(
        400, json={"error_code": "ITEM_LOGIN_REQUIRED", "display_message": TOKEN}
    )
    await plaid.poll_plaid_stream(stream)
    result = (await client.get("/api/streams")).json()[0]
    assert not result["enabled"] and "Reconnect" in result["last_error"]
    assert TOKEN not in result["last_error"]


async def test_resuming_pending_setup_reuses_issued_link_token(client, bank):
    calls, _ = bank
    first, cap = await start(client)
    second, replacement = await start(client)
    assert first == second and cap != replacement
    assert [url for url, _ in calls].count("/link/token/create") == 1
    assert (await complete(client, cap)).status_code == 409
    assert (await complete(client, replacement)).is_success


async def test_disconnect_and_reset_wait_for_active_poll(client, bank):
    from lucid.streams.service import stream_poll_lock

    sid = await connect(client)
    path = f"/api/streams/{sid}"
    async with stream_poll_lock(UUID(sid)) as acquired:
        assert acquired
        for response in (await client.delete(path), await client.post(path + "/reset-cursor")):
            assert response.status_code == 409
            assert response.json()["error"]["code"] == "poll_running"
        async with async_session() as session:
            assert (await session.get(Stream, UUID(sid))).secret_id is not None
    assert (await client.post(path + "/reset-cursor")).is_success
    assert (await client.delete(path)).is_success
    async with async_session() as session:
        assert await session.get(Stream, UUID(sid)) is None
        assert await session.scalar(select(func.count()).select_from(EncryptedSecret)) == 0


async def test_removed_item_requires_new_link_and_disabled_stream_retains_history(client, bank):
    _, replies = bank
    sid = await connect(client)
    async with async_session() as session:
        stream = await session.get(Stream, UUID(sid))
    await plaid.poll_plaid_stream(stream)
    replies["/transactions/sync"] = lambda _: httpx.Response(
        400, json={"error_code": "ITEM_NOT_FOUND", "error_message": TOKEN}
    )
    await plaid.poll_plaid_stream(stream)
    saved = (await client.get("/api/streams")).json()[0]
    assert not saved["enabled"] and "Connect another bank" in saved["last_error"]
    assert TOKEN not in saved["last_error"]
    async with async_session() as session:
        assert await session.scalar(select(func.count()).select_from(Document)) == 1


async def test_no_eligible_accounts_can_be_reviewed_and_cancelled(client, bank):
    _, replies = bank
    sid, cap = await start(client)
    replies["/accounts/get"] = lambda _: httpx.Response(
        200, json={"accounts": [{**account(), "type": "investment"}], "item": {"item_id": ITEM}}
    )
    assert (await complete(client, cap)).is_success
    status = (await client.get(f"{BASE}/connect/{sid}")).json()
    assert status["status"] == "select_accounts" and status["accounts"] == []
    assert (await activate(client, sid)).status_code == 400
    assert (await client.delete(f"{BASE}/connect/{sid}")).is_success
    async with async_session() as session:
        setup = await session.get(PlaidSetup, sid)
        assert setup.status == "cancelled" and setup.token_ciphertext is None
        assert await session.scalar(select(func.count()).select_from(Stream)) == 0


async def test_isolated_sandbox_poll_routing_recovery_and_cadence(client, bank, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from lucid.workers import plaid_scoped as worker

    # Pre-upgrade API defers this request to the normal poll queue.
    sid = await connect(client)
    monkeypatch.setenv("LUCID_PLAID_SANDBOX_WORKER", "1")
    profile = worker.configured_profile()
    async with worker.app.open_async():
        manager = worker.app.job_manager
        registered = await manager.register_worker()
        (legacy,) = await worker.next_jobs(profile)
        assert legacy.queue_name == "poll"
        monkeypatch.setenv("LUCID_SANDBOX_LEGACY_JOB", str(legacy.id))
        assert await worker.claim(legacy, registered, profile)
        await worker.schedule_due(profile, datetime.now(UTC))
        result = await client.post(f"/api/streams/{sid}/poll")
        assert result.is_success and result.json()["sync_status"] == "running"
        assert not await worker.next_jobs(profile)

        # SIGKILL-style orphan: native worker id vanishes, job must recover in
        # place without ever touching unrelated work.
        await manager.unregister_worker(registered)
        await worker.recover_stalled(profile, 60)
        (queued,) = await worker.next_jobs(profile)
        assert queued.id == legacy.id and queued.queue_name == f"psb-{UUID(sid).hex}"
        registered = await manager.register_worker()
        assert await worker.claim(queued, registered, profile)
        await worker.execute(queued, profile)
        assert (await manager.get_job_status_async(queued.id)).value == "succeeded"

        now = datetime.now(UTC)
        await worker.schedule_due(profile, now + timedelta(hours=3))
        assert not await worker.next_jobs(profile)
        await worker.schedule_due(profile, now + timedelta(hours=5))
        await worker.schedule_due(profile, now + timedelta(hours=5))
        (newer,) = await worker.next_jobs(profile)
        assert newer.id != legacy.id and newer.queue_name == queued.queue_name
        assert not await worker.claim(newer, registered, "foreign-profile")
        assert (await manager.get_job_status_async(newer.id)).value == "todo"
        assert not await worker.next_jobs("foreign-profile")
        monkeypatch.setattr(settings, "plaid_environment", "production")
        with pytest.raises(RuntimeError, match="requires the selected Plaid environment"):
            worker.configured_profile()
        await manager.unregister_worker(registered)


async def test_sandbox_worker_never_claims_foreign_head(client, bank, monkeypatch):
    from lucid.workers import plaid_scoped as worker

    async with worker.app.open_async():
        foreign = await poll_stream.configure(priority=9).defer_async(stream_id=str(UUID(int=42)))
        sid = await connect(client)
        monkeypatch.setenv("LUCID_PLAID_SANDBOX_WORKER", "1")
        profile = worker.configured_profile()
        (job,) = await worker.next_jobs(profile)
        manager = worker.app.job_manager
        registered = await manager.register_worker()
        monkeypatch.setenv("LUCID_SANDBOX_LEGACY_JOB", str(job.id))
        assert not await worker.claim(job, registered, profile)
        async with async_session() as session:
            starts = await session.scalar(
                text(
                    "SELECT count(*) FROM procrastinate_events WHERE job_id=:id AND type='started'"
                ),
                {"id": foreign},
            )
            assert starts == 0
        await worker.move_blocked_legacy(job, profile)
        assert (await manager.get_job_status_async(foreign)).value == "todo"
        assert (await manager.get_job_status_async(job.id)).value == "cancelled"
        (moved,) = await worker.next_jobs(profile)
        assert moved.id != job.id and moved.queue_name == f"psb-{UUID(sid).hex}"
        await manager.unregister_worker(registered)


async def test_scoped_scheduler_selects_all_and_only_eligible_streams(client, bank, monkeypatch):
    from datetime import UTC, datetime

    from lucid.workers import plaid_scoped as worker

    monkeypatch.setenv("LUCID_PLAID_SANDBOX_WORKER", "1")
    sid = UUID(await connect(client))
    profile = worker.configured_profile()
    async with async_session() as session, session.begin():
        original = await session.get(Stream, sid)
        for name, enabled, changes in (
            ("second", True, {}),
            ("wrong-profile", True, {"profile": "other"}),
            ("live", True, {"environment": "production"}),
            ("disabled", False, {}),
        ):
            secret = EncryptedSecret(ciphertext="isolated-fixture-only")
            session.add(secret)
            await session.flush()
            clone = Stream(
                kind=original.kind,
                url=f"plaid:{name}",
                secret_id=secret.id,
                enabled=enabled,
                config={**original.config, **changes},
            )
            session.add(clone)
            await session.flush()
            if name == "second":
                second = clone.id
    async with worker.app.open_async():
        await worker.schedule_due(profile, datetime.now(UTC))
        jobs = await worker.next_jobs(profile)
        assert {job.stream_id for job in jobs} == {sid, second}
        assert all(job.queue_name == f"psb-{job.stream_id.hex}" for job in jobs)


@pytest.mark.parametrize(
    "environment,poll_prefix,analysis_prefix",
    [("sandbox", "psb-", "usb-"), ("production", "ppr-", "upr-")],
)
async def test_auto_analyzes_new_plaid_transaction_and_leaves_manual_requests_held(
    client, bank, monkeypatch, environment, poll_prefix, analysis_prefix
):
    from lucid.understanding.service import queue_understanding
    from lucid.workers import plaid_scoped as polls
    from lucid.workers import plaid_understanding as analysis
    from tests.test_understanding import RuntimeDouble

    monkeypatch.setenv("LUCID_PLAID_WORKER_ENVIRONMENT", environment)
    monkeypatch.setattr(settings, "plaid_environment", environment)
    monkeypatch.setattr(settings, "understanding_enabled", True)
    monkeypatch.setattr(
        "lucid.understanding.service.LocalRuntime", lambda **kwargs: RuntimeDouble()
    )
    monkeypatch.setattr(
        "lucid.llm.summarize",
        AsyncMock(
            return_value=SummaryResult(summary="Synthetic transaction summary.", abstract=None)
        ),
    )
    profile = polls.configured_profile()
    sid = UUID(await connect(client))
    async with polls.app.open_async():
        mgr = polls.app.job_manager
        worker = await mgr.register_worker()
        (initial,) = await polls.next_jobs(profile)
        assert initial.queue_name == f"{poll_prefix}{sid.hex}"
        assert await polls.claim(initial, worker, profile)
        await polls.execute(initial, profile)
        (candidate,) = await analysis.choose(profile, [])
        assert candidate.queue_name == f"{analysis_prefix}{candidate.run.hex}"
        assert not await analysis.choose("foreign-profile", [])
        assert await analysis.claim(candidate, worker, profile, [])
        await analysis.execute(candidate, profile)
        assert (await mgr.get_job_status_async(candidate.job)).value == "succeeded"
        async with async_session() as session, session.begin():
            doc = await session.scalar(select(Document).where(Document.stream_id == sid))
            provenance = await session.scalar(
                text(
                    "SELECT payload->'coverage' FROM evidence_versions WHERE document_id=:doc "
                    "AND generation=:generation"
                ),
                {"doc": doc.id, "generation": doc.evidence_generation},
            )
            assert provenance["plaid_environment"] == environment
            assert provenance["plaid_profile"] == profile
            state = await session.execute(
                text(
                    "SELECT status,attempt,report->>'status',finished_at "
                    "FROM understanding_runs WHERE id=:id"
                ),
                {"id": candidate.run},
            )
            status, attempt, report, finished = state.one()
            assert (
                finished
                and attempt == 1
                and status == report
                and status in ("partial", "succeeded")
            )
            await queue_understanding(session, doc.id, retry=True)
        assert not await analysis.choose(profile, [])
        await mgr.unregister_worker(worker)


async def test_legacy_analysis_claims_only_pinned_native_ids_and_respects_domain_lease(
    client, bank, monkeypatch
):
    from lucid.workers import plaid_scoped as polls
    from lucid.workers import plaid_understanding as analysis

    monkeypatch.setattr(settings, "understanding_enabled", True)
    sid = await connect(client)
    await poll_stream(stream_id=sid)
    monkeypatch.setenv("LUCID_PLAID_SANDBOX_WORKER", "1")
    profile = polls.configured_profile()
    async with async_session() as session:
        legacy = await session.scalar(
            text("SELECT id FROM procrastinate_jobs WHERE task_name='understand_document_by_id'")
        )
    assert not await analysis.choose(profile, [])
    (job,) = await analysis.choose(profile, [legacy])
    assert job.job == legacy and job.queue_name == "ingest"
    async with polls.app.open_async():
        mgr = polls.app.job_manager
        worker = await mgr.register_worker()
        assert not await analysis.claim(job, worker, "other", [legacy])
        assert (await mgr.get_job_status_async(legacy)).value == "todo"
        assert await analysis.claim(job, worker, profile, [legacy])
        await mgr.unregister_worker(worker)
        async with async_session() as session, session.begin():
            await session.execute(
                text(
                    "UPDATE understanding_runs SET status='running',started_at=now() WHERE id=:id"
                ),
                {"id": job.run},
            )
        await analysis.recover(profile, [legacy])
        assert (await mgr.get_job_status_async(legacy)).value == "doing"
        async with async_session() as session, session.begin():
            await session.execute(
                text(
                    "UPDATE understanding_runs SET started_at=now()-interval '1 hour' WHERE id=:id"
                ),
                {"id": job.run},
            )
        await analysis.recover(profile, [legacy])
        (again,) = await analysis.choose(profile, [])
        assert again.job == legacy and again.queue_name == f"usb-{job.run.hex}"


async def test_production_scope_refuses_sandbox_stream_and_legacy_jobs(client, bank, monkeypatch):
    from lucid.workers import plaid_scoped as worker
    from lucid.workers import plaid_understanding as analysis

    calls, _ = bank
    # A pre-upgrade Sandbox bank has a held generic poll.
    sandbox_id = await connect(client)
    async with async_session() as session:
        legacy = await session.scalar(text("SELECT id FROM procrastinate_jobs"))
    before = len(calls)
    monkeypatch.setenv("LUCID_PLAID_WORKER_ENVIRONMENT", "production")
    with pytest.raises(RuntimeError, match="selected Plaid environment"):
        worker.configured_profile()
    monkeypatch.setattr(settings, "plaid_environment", "production")
    monkeypatch.setenv("LUCID_SANDBOX_LEGACY_JOB", str(legacy))
    monkeypatch.setenv("LUCID_SANDBOX_ANALYSIS_LEGACY_IDS", str(legacy))
    with pytest.raises(RuntimeError, match="requires local Understanding"):
        worker.configured_profile()
    monkeypatch.setattr(settings, "understanding_enabled", True)
    profile = worker.configured_profile()
    assert worker.legacy_poll_id() == 0 and analysis.legacy_ids() == []
    assert not await worker.next_jobs(profile)
    assert not await analysis.choose(profile, [legacy])
    assert (await client.post(f"/api/streams/{sandbox_id}/poll")).status_code == 409
    for path, token in (
        ("/accounts/get", {"access_token": "access-sandbox-fixture"}),
        ("/item/public_token/exchange", {"public_token": "public-sandbox-fixture"}),
    ):
        with pytest.raises(plaid_client.PlaidError, match="configuration_changed"):
            await plaid_client.call(path, token)
    assert len(calls) == before
    async with async_session() as session:
        assert (
            await session.scalar(
                text("SELECT status FROM procrastinate_jobs WHERE id=:id"), {"id": legacy}
            )
            == "todo"
        )
        stream = await session.get(Stream, UUID(sandbox_id))
        assert stream.enabled and stream.last_polled_at is None and stream.last_error is None
    prod_id = await connect(client)
    (job,) = await worker.next_jobs(profile)
    assert job.stream_id == UUID(prod_id) and job.queue_name == f"ppr-{UUID(prod_id).hex}"
    # Corrupt mutable config must not retag the original Item identity.
    async with async_session() as session, session.begin():
        linked = await session.get(Stream, UUID(prod_id))
        linked.url = f"plaid:sandbox:{profile}:fixture"
    assert not await worker.next_jobs(profile)
    before = len(calls)
    assert (await client.post(f"/api/streams/{prod_id}/poll")).status_code == 409
    repair = await client.post(f"{BASE}/connect", json={"stream_id": prod_id})
    assert repair.status_code == 400
    assert len(calls) == before
    monkeypatch.setenv("LUCID_PLAID_SANDBOX_WORKER", "1")
    with pytest.raises(ValueError, match="exactly one"):
        worker.configured_profile()


async def test_institution_and_selected_account_display_survive_repair_before_poll(client, bank):
    calls, replies = bank
    rows = [
        account(),
        {**account("savings"), "name": "Savings", "mask": "0472"},
        {**account("other"), "name": "Never selected"},
    ]
    item = {"item_id": ITEM, "institution_id": "ins_fixture", "institution_name": "Fixture Bank"}
    replies["/accounts/get"] = lambda _: httpx.Response(200, json={"accounts": rows, "item": item})
    setup, cap = await start(client)
    assert (await complete(client, cap)).is_success
    # OAuth/browser discovery may be the only response to include the bank name.
    assert "institution_id" not in (await client.get(f"{BASE}/connect/{setup}")).text
    item.pop("institution_name")
    model = (await activate(client, setup, ["savings", ACCOUNT])).json()
    assert model["title"] == "Fixture Bank" and model["last_polled_at"] is None
    assert model["selected_accounts"] == [
        {"name": "Savings", "last_four": "0472"},
        {"name": "Checking", "last_four": "0000"},
    ]
    assert model["config"] == {"account_ids": ["savings", ACCOUNT], "environment": "sandbox"}
    assert all(v not in json.dumps(model) for v in (ITEM, TOKEN, "ins_fixture", "Never selected"))
    assert "/institutions/get_by_id" not in [path for path, _ in calls]
    stream_id = model["id"]
    setup, cap = await start(client, stream_id)
    assert (await complete(client, cap)).is_success
    repaired = (await activate(client, setup, [ACCOUNT])).json()
    assert repaired["id"] == stream_id and repaired["title"] == "Fixture Bank"
    assert repaired["selected_accounts"] == [{"name": "Checking", "last_four": "0000"}]
    before = len(calls)
    assert (await client.get("/api/streams")).json()[0]["selected_accounts"] == repaired[
        "selected_accounts"
    ]
    assert len(calls) == before
    assert "/institutions/get_by_id" not in [path for path, _ in calls]


@pytest.mark.parametrize("custom_title", [None, "Household"])
async def test_bank_display_backfill_preserves_subscription_and_job_state(
    client, bank, custom_title
):
    from lucid.streams.plaid_display import backfill
    from lucid.streams.service import stream_poll_lock

    calls, replies = bank
    sid = UUID(await connect(client))
    async with async_session() as session, session.begin():
        row = await session.get(Stream, sid)
        row.config = {k: v for k, v in row.config.items() if k != "display"}
        row.title = custom_title or "Plaid — Checking"
        row.cursor = {
            "accounts": {ACCOUNT: {"name": "Checking", "cursor": "opaque-test"}},
            "offset": 0,
        }

    async def protected_state():
        async with async_session() as session:
            row = await session.get(Stream, sid)
            jobs = list(
                await session.execute(
                    text("SELECT id,status,args FROM procrastinate_jobs ORDER BY id")
                )
            )
            return (
                row.id,
                row.url,
                row.secret_id,
                await reveal_encrypted_secret(row.secret_id),
                {k: v for k, v in row.config.items() if k != "display"},
                row.cursor,
                row.enabled,
                row.poll_interval_seconds,
                row.last_polled_at,
                row.last_success_at,
                row.last_error,
                row.consecutive_failures,
                jobs,
            )

    baseline = await protected_state()
    replies["/accounts/get"] = lambda _: httpx.Response(
        200,
        json={"accounts": [account()], "item": {"item_id": ITEM, "institution_id": "ins_fixture"}},
    )

    def directory(body):
        assert "access_token" not in body and body["country_codes"] == ["US"]
        return httpx.Response(
            200,
            json={
                "institution": {"institution_id": "ins_fixture", "name": "Fixture Credit Union"}
            },
        )

    replies["/institutions/get_by_id"] = directory
    before = len(calls)
    async with stream_poll_lock(sid) as locked:
        assert locked
        with pytest.raises(plaid_client.PlaidError, match="poll_running"):
            await backfill(sid)
    assert len(calls) == before
    metadata = await backfill(sid)
    assert metadata == {
        "institution_available": True,
        "institution_title": not custom_title,
        "selected_count": 1,
        "labeled_count": 1,
    }
    assert await backfill(sid) == metadata
    assert [path for path, _ in calls[before:]] == ["/accounts/get", "/institutions/get_by_id"]
    model = (await client.get("/api/streams")).json()[0]
    assert model["title"] == (custom_title or "Fixture Credit Union")
    assert model["selected_accounts"] == [{"name": "Checking", "last_four": "0000"}]
    assert await protected_state() == baseline


async def test_missing_directory_metadata_does_not_stop_activation_or_natural_refresh(
    client, bank
):
    calls, replies = bank
    item = {"item_id": ITEM, "institution_id": "ins_fixture"}
    replies["/accounts/get"] = lambda _: httpx.Response(
        200, json={"accounts": [account()], "item": item}
    )
    replies["/institutions/get_by_id"] = lambda _: httpx.Response(503, json={})
    sid = await connect(client)
    before = len(calls)
    assert (await client.get("/api/streams")).json()[0]["title"] == "Bank connection"
    assert len(calls) == before
    item["institution_name"] = "Recovered Bank"
    await poll_stream(stream_id=sid)
    model = (await client.get("/api/streams")).json()[0]
    assert model["title"] == "Recovered Bank" and model["last_success_at"]


async def test_legacy_accounts_preserve_slots_and_wrong_item_cannot_update_display(client, bank):
    from lucid.streams.plaid_display import backfill

    _, replies = bank
    sid = UUID(await connect(client))
    async with async_session() as session, session.begin():
        row = await session.get(Stream, sid)
        row.title = "Plaid — Checking"
        row.config = {k: v for k, v in row.config.items() if k != "display"}
        row.config = {**row.config, "account_ids": ["missing", ACCOUNT]}
        row.cursor = {"accounts": {ACCOUNT: {"name": "Stored Checking"}}}
    model = (await client.get("/api/streams")).json()[0]
    assert model["selected_accounts"] == [
        {"name": "Selected account", "last_four": None},
        {"name": "Stored Checking", "last_four": None},
    ]
    replies["/accounts/get"] = lambda _: httpx.Response(
        200,
        json={
            "item": {"item_id": "foreign-fixture", "institution_name": "Wrong Bank"},
            "accounts": [account()],
        },
    )
    with pytest.raises(plaid_client.PlaidError, match="invalid_response"):
        await backfill(sid)
    assert (await client.get("/api/streams")).json()[0] == model


def test_provider_categories_preserve_partial_fields_and_raw_codes():
    base = transaction(amount=Decimal("12.34"))
    legacy = plaid_client.transaction(base, ACCOUNT)
    for category in (None, {}, {"confidence_level": None}):
        empty = {**base, "personal_finance_category": category, "merchant_category_code": None}
        assert plaid_client.transaction(empty, ACCOUNT) == legacy
    assert "personal_finance_category" not in legacy and "merchant_category_code" not in legacy

    partial = {"primary": "TRAVEL", "confidence_level": None, "unknown": "unretained"}
    facts = plaid_client.transaction(
        {**base, "personal_finance_category": partial, "merchant_category_code": "0123"}, ACCOUNT
    )
    assert facts == {
        **legacy,
        "personal_finance_category": {"primary": "TRAVEL", "confidence_level": None},
        "merchant_category_code": "0123",
    }
    assert plaid_client.transaction_categories({"merchant_category_code": "0000"}) == {
        "merchant_category_code": "0000"
    }


async def test_category_only_revision_versions_evidence_without_reembedding(client, bank):
    from lucid.models.knowledge import Chunk, EvidenceVersion

    _, replies = bank
    stream_id = UUID(await connect(client))
    async with async_session() as session:
        stream = await session.get(Stream, stream_id)
    await plaid.poll_plaid_stream(stream)

    async def read_current():
        async with async_session() as session:
            doc = (await session.scalars(select(Document))).one()
            evidence = await session.scalar(
                select(EvidenceVersion.payload).where(
                    EvidenceVersion.document_id == doc.id,
                    EvidenceVersion.generation == doc.evidence_generation,
                )
            )
            observations = (
                await session.scalars(
                    select(SourceObservation)
                    .where(SourceObservation.record_type == "transaction")
                    .order_by(SourceObservation.id)
                )
            ).all()
            assert observations[-1].fingerprint == doc.source_meta["observation_fingerprint"]
            assert all(row.document_id == doc.id for row in observations)
            return doc, evidence["structured"], observations

    doc, initial, _ = await read_current()
    async with async_session() as session:
        original_chunks = set(await session.scalars(select(Chunk.id)))
    assert original_chunks and "personal_finance_category" not in initial
    full = {
        "primary": "GENERAL_MERCHANDISE",
        "detailed": "GENERAL_MERCHANDISE_BOOKSTORES_AND_NEWSSTANDS",
        "confidence_level": "HIGH",
        "version": "v2",
    }
    categories = {"personal_finance_category": full, "merchant_category_code": "0123"}
    replies["/transactions/sync"] = lambda _: httpx.Response(
        200, json=page(modified=[transaction(**categories)], next_cursor="categorized")
    )
    with patch("lucid.ingest.service.embed_texts", new_callable=AsyncMock) as embed:
        await plaid.poll_plaid_stream(stream)
        await plaid.poll_plaid_stream(stream)
        embed.assert_not_awaited()
    updated, enriched, history = await read_current()
    assert updated.id == doc.id and updated.evidence_generation != doc.evidence_generation
    assert updated.raw_content == doc.raw_content
    assert enriched == {**initial, **categories}
    assert len(history) == 2 and history[1].payload == {**history[0].payload, **categories}
    async with async_session() as session:
        assert set(await session.scalars(select(Chunk.id))) == original_chunks
        assert await session.scalar(select(func.count()).select_from(EvidenceVersion)) == 2
        assert (await session.get(Stream, stream_id)).cursor["accounts"][ACCOUNT]["cursor"] == (
            "categorized"
        )

    # A later full provider update can clear optional fields. History remains immutable.
    replacement = {"personal_finance_category": {"primary": "ENTERTAINMENT"}}
    replies["/transactions/sync"] = lambda _: httpx.Response(
        200, json=page(modified=[transaction(**replacement, merchant_category_code=None)])
    )
    await plaid.poll_plaid_stream(stream)
    _, revised, history = await read_current()
    assert revised == {**initial, **replacement}
    assert history[1].payload["merchant_category_code"] == "0123" and len(history) == 3
    replies["/transactions/sync"] = lambda _: httpx.Response(
        200, json=page(removed=[{"transaction_id": "txn-pending"}])
    )
    await plaid.poll_plaid_stream(stream)
    removed, tombstone, history = await read_current()
    assert removed.id == doc.id and tombstone["status"] == "removed"
    assert not categories.keys() & tombstone.keys() and len(history) == 4


async def test_modified_category_confirmation_and_withdrawal_preserve_historical_evidence(
    client, bank
):
    from lucid.models.knowledge import EvidenceVersion
    from lucid.streams.plaid_categories import SUPPLEMENT_TYPE, append_category_supplement

    _, replies = bank
    stream_id = UUID(await connect(client))
    async with async_session() as s:
        stream = await s.get(Stream, stream_id)
    await plaid.poll_plaid_stream(stream)
    supplied = {
        "personal_finance_category": {"primary": "TRAVEL"},
        "merchant_category_code": "0123",
    }
    async with async_session() as s, s.begin():
        doc = (await s.scalars(select(Document))).one()
        original = (
            await s.scalars(
                select(SourceObservation).where(SourceObservation.record_type == "transaction")
            )
        ).one()
        assert await append_category_supplement(s, original, supplied)

    async def modify(**fields):
        replies["/transactions/sync"] = lambda _: httpx.Response(
            200, json=page(modified=[transaction(**fields)])
        )
        await plaid.poll_plaid_stream(stream)
        detail = (await client.get(f"/api/documents/{doc.id}")).json()
        return detail["source_meta"].get("plaid_transaction_categories", {})

    # Equal provider facts confirm the already visible supplement; omissions do not withdraw it.
    assert await modify(**supplied) == supplied
    assert await modify() == supplied
    assert await modify(merchant_category_code=None) == {
        "personal_finance_category": {"primary": "TRAVEL"}
    }
    assert await modify(merchant_category_code=None) == {
        "personal_finance_category": {"primary": "TRAVEL"}
    }
    async with async_session() as s, s.begin():
        assert not await append_category_supplement(s, original, supplied)
        persisted = await s.get(Document, doc.id)
        assert persisted.evidence_generation == doc.evidence_generation
        assert persisted.source_meta["source_observation_id"] == original.id
        assert await s.scalar(select(func.count()).select_from(EvidenceVersion)) == 1
        supplements = (
            await s.scalars(
                select(SourceObservation)
                .where(SourceObservation.record_type == SUPPLEMENT_TYPE)
                .order_by(SourceObservation.id)
            )
        ).all()
        assert len(supplements) == 2
        assert supplements[0].payload["merchant_category_code"] == "0123"
        assert supplements[1].payload["withdrawn"] == ["merchant_category_code"]

    assert await modify(personal_finance_category=None) == {}
    assert await modify() == {}
    # A fresh non-null value from ordinary sync supersedes the prior explicit withdrawal.
    assert await modify(merchant_category_code="0042") == {"merchant_category_code": "0042"}
    async with async_session() as s:
        assert (await s.get(Document, doc.id)).evidence_generation != doc.evidence_generation
        assert await s.scalar(select(func.count()).select_from(EvidenceVersion)) == 2


async def test_staged_delta_resumes_without_refetch_and_applies_newer_versions_later(
    client, bank, monkeypatch
):
    from lucid.models.knowledge import PlaidSyncBatch

    calls, replies = bank
    sid = UUID(await connect(client))
    async with async_session() as session:
        stream = await session.get(Stream, sid)
    replies["/transactions/sync"] = lambda _: httpx.Response(
        200,
        json=page(
            added=[transaction(transaction_id=str(i)) for i in range(3)], next_cursor="first"
        ),
    )
    monkeypatch.setattr(plaid, "SLICE_ENTRIES", 1)
    await plaid.poll_plaid_stream(stream)
    async with async_session() as session:
        saved = await session.get(Stream, sid)
        batch = await session.get(PlaidSyncBatch, (sid, ACCOUNT))
        assert batch.applied == 1 and not saved.cursor["accounts"][ACCOUNT].get("cursor")
        assert saved.consecutive_failures == 0 and saved.last_success_at is None
        assert (saved.plaid_next_poll_at - saved.last_polled_at).total_seconds() == 60
    snapshot = len(calls)

    # First delta is immutable, even when Plaid now reports newer information.
    def correction(body):
        assert body["cursor"] == "first"
        return httpx.Response(
            200,
            json=page(
                modified=[transaction(transaction_id="1", pending=False)], next_cursor="second"
            ),
        )

    replies["/transactions/sync"] = correction
    await plaid.poll_plaid_stream(stream)
    await plaid.poll_plaid_stream(stream)
    assert len(calls) == snapshot
    async with async_session() as session:
        saved = await session.get(Stream, sid)
        assert saved.cursor["accounts"][ACCOUNT]["cursor"] == "first" and saved.last_success_at
        assert saved.plaid_next_poll_at is None
        assert await session.get(PlaidSyncBatch, (sid, ACCOUNT)) is None
    await plaid.poll_plaid_stream(stream)
    async with async_session() as session:
        assert (await session.get(Stream, sid)).cursor["accounts"][ACCOUNT]["cursor"] == "second"
        assert await session.scalar(select(func.count()).select_from(Document)) == 3
        versions = list(
            await session.scalars(
                select(SourceObservation)
                .where(SourceObservation.external_id == f"{ACCOUNT}:1")
                .order_by(SourceObservation.id)
            )
        )
        assert [r.payload["status"] for r in versions] == ["pending", "posted"]
        assert versions[0].document_id == versions[1].document_id


@pytest.mark.parametrize("legacy", [False, True])
async def test_timeout_during_new_document_keeps_identity_and_recovers_same_journal_row(
    client, bank, monkeypatch, legacy
):
    from lucid.ingest import service
    from lucid.models.knowledge import PlaidSyncBatch

    sid = UUID(await connect(client))
    async with async_session() as session:
        stream = await session.get(Stream, sid)
    original = service.embed_texts
    # Cancel at the same boundary as the ten-minute poll deadline. The committed
    # source evidence and stream identity already exist; a later attempt recovers them.
    import asyncio

    async def interrupt(_texts):
        raise asyncio.CancelledError()

    monkeypatch.setattr(service, "embed_texts", interrupt)
    with pytest.raises(asyncio.CancelledError):
        await plaid.poll_plaid_stream(stream)
    async with async_session() as session:
        doc = await session.scalar(select(Document).where(Document.stream_id == sid))
        oid = await session.scalar(
            select(SourceObservation.id).where(SourceObservation.record_type == "transaction")
        )
        assert doc and doc.status.value == "processing" and oid
        assert (await session.get(PlaidSyncBatch, (sid, ACCOUNT))).applied == 0
        if legacy:
            # Recreate the installed old failure shape: exact evidence, no stream identity.
            doc.stream_id = doc.external_id = None
            await session.commit()
    before = len(bank[0])
    monkeypatch.setattr(service, "embed_texts", original)
    await plaid.poll_plaid_stream(stream)
    assert len(bank[0]) == before
    async with async_session() as session:
        assert await session.scalar(select(func.count()).select_from(Document)) == 1
        assert (await session.get(Document, doc.id)).status.value == "ready"
        assert (await session.get(SourceObservation, oid)).document_id == doc.id
        assert await session.get(PlaidSyncBatch, (sid, ACCOUNT)) is None


@pytest.mark.parametrize(
    "failure,word", [("timeout", "timed out"), ("api", "unavailable"), ("limit", "fewer")]
)
async def test_repeated_transient_failures_back_off_and_recover(client, bank, failure, word):
    _, replies = bank
    sid = UUID(await connect(client))
    async with async_session() as session:
        stream = await session.get(Stream, sid)

    def unavailable(_body):
        if failure == "timeout":
            raise TimeoutError()
        if failure == "api":
            return httpx.Response(503, content=b"private unreadable upstream response")
        return httpx.Response(
            400, json={"error_type": "RATE_LIMIT_EXCEEDED", "error_message": TOKEN}
        )

    replies["/accounts/get"] = unavailable
    for index, delay in enumerate([300, 600, 1200, 2400, 4800, 9600, 14400, 14400], 1):
        await plaid.poll_plaid_stream(stream)
        async with async_session() as session:
            row = await session.get(Stream, sid)
            assert row.enabled and row.consecutive_failures == index
            assert (row.plaid_next_poll_at - row.last_polled_at).total_seconds() == delay
            assert (
                row.last_success_at is None
                and word in row.last_error
                and TOKEN not in row.last_error
            )
            assert not (row.cursor or {}).get("accounts", {}).get(ACCOUNT, {}).get("cursor")
    assert (await client.get("/api/streams")).json()[0]["retry_at"]
    del replies["/accounts/get"]
    await plaid.poll_plaid_stream(stream)
    result = (await client.get("/api/streams")).json()[0]
    assert result["enabled"] and result["retry_at"] is None and result["last_error"] is None
    assert result["consecutive_failures"] == 0 and result["last_success_at"]


async def test_shared_and_scoped_schedulers_respect_exact_continuation_deadline(
    client, bank, monkeypatch
):
    from datetime import UTC, datetime, timedelta

    from lucid.workers import plaid_scoped, streams

    monkeypatch.setenv("LUCID_PLAID_WORKER_ENVIRONMENT", "sandbox")
    monkeypatch.setattr(plaid, "SLICE_ENTRIES", 1)
    bank[1]["/transactions/sync"] = lambda _: httpx.Response(
        200, json=page(added=[transaction(transaction_id=str(n)) for n in range(2)])
    )
    sid = UUID(await connect(client))
    profile = plaid_scoped.configured_profile()
    async with plaid_scoped.app.open_async():
        mgr = plaid_scoped.app.job_manager
        worker = await mgr.register_worker()
        (job,) = await plaid_scoped.next_jobs(profile)
        assert await plaid_scoped.claim(job, worker, profile)
        await plaid_scoped.execute(job, profile)
        assert (await mgr.get_job_status_async(job.id)).value == "succeeded"
        async with async_session() as session:
            saved = await session.get(Stream, sid)
            due = saved.plaid_next_poll_at
            assert saved.last_success_at is None and saved.last_error is None
        await plaid_scoped.schedule_due(profile, due - timedelta(microseconds=1))
        assert not await plaid_scoped.next_jobs(profile)
        queued = AsyncMock()
        monkeypatch.setattr(streams, "enqueue_stream_poll", queued)
        await streams.scheduler_tick(0)
        queued.assert_not_awaited()
        await plaid_scoped.schedule_due(profile, due)
        (next_job,) = await plaid_scoped.next_jobs(profile)
        assert next_job.stream_id == sid
        # Ordinary worker also honors the expedited deadline instead of waiting 4h.
        async with async_session() as session, session.begin():
            (await session.get(Stream, sid)).plaid_next_poll_at = datetime.now(UTC) - timedelta(
                seconds=1
            )
        await streams.scheduler_tick(0)
        assert queued.await_args.args[0].id == sid
        assert await plaid_scoped.claim(next_job, worker, profile)
        await plaid_scoped.execute(next_job, profile)
        assert (await mgr.get_job_status_async(next_job.id)).value == "succeeded"
        async with async_session() as session:
            saved = await session.get(Stream, sid)
            assert saved.last_success_at and saved.plaid_next_poll_at is None


@pytest.mark.parametrize(
    "code,word",
    [
        ("INVALID_API_KEYS", "credentials"),
        ("TRANSACTIONS_SYNC_ITEM_LIMIT_EXCEEDED", "support"),
    ],
)
async def test_known_permanent_failures_pause_without_retrying(client, bank, code, word):
    sid = UUID(await connect(client))
    calls, replies = bank
    replies["/transactions/sync"] = lambda _: httpx.Response(
        400,
        json={
            "error_code": code,
            "error_message": TOKEN,
        },
    )
    async with async_session() as session:
        saved = await session.get(Stream, sid)
    await plaid.poll_plaid_stream(saved)
    status = (await client.get("/api/streams")).json()[0]
    assert not status["enabled"] and status["retry_at"] is None
    assert word in status["last_error"] and TOKEN not in status["last_error"]
    prior = len(calls)
    await plaid.poll_plaid_stream(saved)
    assert len(calls) == prior
