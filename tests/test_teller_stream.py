"""Lucid-derived Teller adapter: real isolated SQL/queue, fixture bank/models."""

import json
import ssl
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from sqlalchemy import func, select, text

from hermione.api.app import app as api
from hermione.config import settings
from hermione.db import async_session
from hermione.ingest.streams import teller, teller_client
from hermione.llm import SummaryResult
from hermione.models.knowledge import (
    Document,
    EncryptedSecret,
    SourceObservation,
    Stream,
    StreamKind,
)
from hermione.secrets import reveal_encrypted_secret
from hermione.streams import teller_setup
from hermione.streams.service import create_stream

KEY = "r7gp2N-4eaDeTHgrkh4KvQaM2MQv5c0A6A5jDFR5wJ0="
TOKEN = "fixture_enrollment_token"
ACCOUNT = "acc_fixture1"
SECOND = "acc_fixture2"
ENROLLMENT = "enr_fixture1"
TRANSACTION = "txn_fixture1"


def account(account_id=ACCOUNT, **changes):
    row = {
        "id": account_id,
        "enrollment_id": ENROLLMENT,
        "currency": "USD",
        "name": "Checking",
        "last_four": "1234",
        "type": "depository",
        "subtype": "checking",
        "status": "open",
        "institution": {"id": "fixturebank", "name": "Fixture Bank"},
        "links": {
            kind: f"https://api.teller.io/accounts/{account_id}/{kind}"
            for kind in ("transactions", "balances")
        },
        "account_number": "NEVER-STORE",
    }
    row.update(changes)
    return row


def transaction(account_id=ACCOUNT, **changes):
    row = {
        "id": TRANSACTION,
        "account_id": account_id,
        "amount": "-22.99",
        "date": "2026-11-20",
        "description": "Fixture book purchase",
        "status": "pending",
        "type": "card_payment",
        "running_balance": "977.01",
        "details": {
            "processing_status": "complete",
            "category": "shopping",
            "counterparty": {"name": "Fixture Books", "type": "organization"},
        },
        "secret": TOKEN,
    }
    row.update(changes)
    return row


@pytest.fixture(autouse=True)
def configuration(monkeypatch):
    monkeypatch.setenv("HERMIONE_ENCRYPTION_KEY", KEY)
    for name, value in {
        "teller_application_id": "app_fixture",
        "teller_environment": "sandbox",
        "teller_cert_path": "",
        "teller_key_path": "",
        "understanding_enabled": False,
        "associations_enabled": False,
        "llm_provider": "ollama",
        "embedding_base_url": "http://127.0.0.1:11434/v1",
        "llm_ollama_base_url": "http://127.0.0.1:11434/v1",
    }.items():
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(teller_setup, "setups", teller_setup.TellerSetups())
    monkeypatch.setattr("hermione.api.routers.teller.setups", teller_setup.setups)
    with (
        patch("hermione.ingest.service.embed_texts", new_callable=AsyncMock) as embed,
        patch(
            "hermione.ingest.service.summarize",
            new_callable=AsyncMock,
            return_value=SummaryResult(summary="A card transaction of USD 22.99.", abstract=None),
        ),
        patch("hermione.ingest.service.derive_title", new_callable=AsyncMock, return_value=None),
        patch("hermione.ingest.service.extract_entities", new_callable=AsyncMock, return_value=[]),
    ):
        embed.side_effect = lambda values: [[0.1] * 768 for _ in values]
        yield


@pytest.fixture
async def client():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api), base_url="http://test"
    ) as c:
        yield c


def provider(monkeypatch, handler):
    original = httpx.AsyncClient

    class FixtureClient(original):
        def __init__(self, **kwargs):
            super().__init__(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(teller_client.httpx, "AsyncClient", FixtureClient)


def handler(request):
    if request.url.path == "/accounts":
        return httpx.Response(200, json=[account(), account(SECOND, name="Savings")])
    if request.url.path.endswith("/balances"):
        key = request.url.path.split("/")[2]
        return httpx.Response(
            200, json={"account_id": key, "ledger": "977.01", "available": "950.00"}
        )
    return httpx.Response(200, json=[transaction(request.url.path.split("/")[2])])


async def new_source(accounts=None):
    return await create_stream(
        kind=StreamKind.teller,
        url="teller:app_fixture:sandbox:" + ENROLLMENT,
        secret_value=TOKEN,
        config={
            "application_id": "app_fixture",
            "environment": "sandbox",
            "enrollment_id": ENROLLMENT,
            "account_ids": accounts or [ACCOUNT],
            "history_start": "2026-11-01",
        },
    )


async def start_and_complete(client):
    response = await client.post(
        "/api/streams/teller/connect", json={"history_start": "2026-11-01"}
    )
    assert response.status_code == 200, response.text
    data = response.json()
    cap = data["url"].split("#")[1]
    response = await client.post(
        "/api/streams/teller/browser/complete", json={"capability": cap, "access_token": TOKEN}
    )
    assert response.status_code == 200, response.text
    return data["id"], cap


async def test_browser_handoff_encrypts_token_and_atomic_selected_account_queue(
    client, monkeypatch
):
    calls = []
    provider(monkeypatch, lambda req: calls.append(req) or handler(req))
    sid, cap = await start_and_complete(client)
    status = await client.get(f"/api/streams/teller/connect/{sid}")
    assert status.json()["status"] == "select_accounts"
    assert len(status.json()["accounts"]) == 2
    assert TOKEN not in status.text and cap not in status.text
    assert "NEVER-STORE" not in status.text
    record = await teller_setup.setups.get(sid)
    assert record.encrypted_token != TOKEN
    response = await client.post(
        f"/api/streams/teller/connect/{sid}/activate", json={"account_ids": [ACCOUNT]}
    )
    assert response.status_code == 200, response.text
    assert response.json()["sync_status"] == "queued"
    assert response.json()["config"]["account_ids"] == [ACCOUNT]
    assert TOKEN not in response.text
    assert not any(SECOND in r.url.path for r in calls)
    async with async_session() as s:
        stream = (await s.scalars(select(Stream))).one()
        secret = await s.get(EncryptedSecret, stream.secret_id)
        assert secret.ciphertext != TOKEN
        assert await reveal_encrypted_secret(stream.secret_id) == TOKEN
        args = await s.scalar(text("SELECT args FROM procrastinate_jobs"))
        assert args == {"stream_id": str(stream.id)}
    assert (await teller_setup.setups.get(sid)).encrypted_token is None
    assert all(r.method == "GET" and r.url.host == "api.teller.io" for r in calls)


async def test_widget_is_isolated_capability_fragment_and_no_token_echo(client, monkeypatch):
    provider(monkeypatch, handler)
    response = await client.get("/api/streams/teller/browser/enroll")
    assert response.status_code == 200
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"
    script = (await client.get("/api/streams/teller/browser/app.js")).text
    assert "history.replaceState" in script and "cdn.teller.io/connect/connect.js" in script
    assert "console.log" not in script
    assert "products:config.products" in script


async def test_session_expiry_cancellation_and_double_callback(client, monkeypatch):
    provider(monkeypatch, handler)
    sid, cap = await start_and_complete(client)
    duplicate = await client.post(
        "/api/streams/teller/browser/complete", json={"capability": cap, "access_token": TOKEN}
    )
    assert duplicate.status_code == 409
    assert (await client.delete(f"/api/streams/teller/connect/{sid}")).status_code == 204
    assert (
        await client.post(
            f"/api/streams/teller/connect/{sid}/activate", json={"account_ids": [ACCOUNT]}
        )
    ).status_code == 409
    async with async_session() as s:
        assert await s.scalar(select(func.count()).select_from(Stream)) == 0
    record, _ = await teller_setup.setups.create("2026-11-01")
    record.expires_at = 0
    assert (await teller_setup.setups.get(record.id)).status == "expired"


async def test_changed_server_profile_cannot_activate_or_poll_existing_token(client, monkeypatch):
    provider(monkeypatch, handler)
    sid, _ = await start_and_complete(client)
    stream = await new_source()
    monkeypatch.setattr(settings, "teller_application_id", "app_other")
    assert (
        await client.post(
            f"/api/streams/teller/connect/{sid}/activate", json={"account_ids": [ACCOUNT]}
        )
    ).status_code == 400
    call = AsyncMock()
    monkeypatch.setattr(teller.TellerClient, "get_accounts", call)
    await teller.poll_teller_stream(stream)
    call.assert_not_awaited()


@pytest.mark.parametrize("selected", [[], ["acc_foreign"], [ACCOUNT, ACCOUNT]])
async def test_foreign_duplicate_or_empty_account_selection_does_not_persist(
    client, monkeypatch, selected
):
    provider(monkeypatch, handler)
    sid, _ = await start_and_complete(client)
    response = await client.post(
        f"/api/streams/teller/connect/{sid}/activate", json={"account_ids": selected}
    )
    assert response.status_code in {400, 422}
    async with async_session() as s:
        assert await s.scalar(select(func.count()).select_from(EncryptedSecret)) == 0


async def test_queue_failure_rolls_back_stream_and_encrypted_secret(client, monkeypatch):
    from hermione.streams.queue import SyncQueueError

    provider(monkeypatch, handler)
    sid, _ = await start_and_complete(client)
    monkeypatch.setattr(
        teller_setup, "enqueue_stream_poll", AsyncMock(side_effect=SyncQueueError("Unavailable"))
    )
    assert (
        await client.post(
            f"/api/streams/teller/connect/{sid}/activate", json={"account_ids": [ACCOUNT]}
        )
    ).status_code == 503
    async with async_session() as s:
        assert await s.scalar(select(func.count()).select_from(Stream)) == 0
        assert await s.scalar(select(func.count()).select_from(EncryptedSecret)) == 0


async def test_reconnect_reuses_enrollment_and_stream_and_rotates_secret_atomically(
    client, monkeypatch
):
    provider(monkeypatch, handler)
    stream = await new_source()
    old_secret = stream.secret_id
    response = await client.post(
        "/api/streams/teller/connect",
        json={"history_start": "2026-11-01", "stream_id": str(stream.id)},
    )
    sid, cap = response.json()["id"], response.json()["url"].split("#")[1]
    cfg = await client.post("/api/streams/teller/browser/config", json={"capability": cap})
    assert cfg.json()["enrollment_id"] == ENROLLMENT
    assert (
        await client.post(
            "/api/streams/teller/browser/complete", json={"capability": cap, "access_token": TOKEN}
        )
    ).status_code == 200
    result = await client.post(
        f"/api/streams/teller/connect/{sid}/activate", json={"account_ids": [ACCOUNT]}
    )
    assert result.status_code == 200, result.text
    assert result.json()["id"] == str(stream.id)
    async with async_session() as s:
        assert await s.scalar(select(func.count()).select_from(Stream)) == 1
        assert await s.scalar(select(func.count()).select_from(EncryptedSecret)) == 1
        saved = await s.get(Stream, stream.id)
        assert saved.secret_id != old_secret
        assert await reveal_encrypted_secret(saved.secret_id) == TOKEN


async def test_native_initial_job_runs_on_selected_accounts_only(client, monkeypatch):
    import os

    import procrastinate

    from hermione.workers.streams import poll_stream

    calls = []
    provider(monkeypatch, lambda req: calls.append(req) or handler(req))
    sid, _ = await start_and_complete(client)
    assert (
        await client.post(
            f"/api/streams/teller/connect/{sid}/activate", json={"account_ids": [ACCOUNT]}
        )
    ).status_code == 200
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
    assert not any(SECOND in req.url.path for req in calls)
    response = await client.get("/api/streams")
    assert response.json()[0]["sync_coverage"]["accounts"][0]["ledger_balance"] == "977.01"
    assert TOKEN not in response.text
    async with async_session() as s:
        assert await s.scalar(select(func.count()).select_from(Document)) == 1
        assert await s.scalar(text("SELECT count(*) FROM procrastinate_jobs")) == 0


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500, 302])
async def test_provider_failures_are_safe_and_redirects_not_followed(monkeypatch, status):
    calls = []
    provider(
        monkeypatch,
        lambda req: (
            calls.append(req)
            or httpx.Response(
                status, text=TOKEN, headers={"location": "https://evil.invalid/?token=" + TOKEN}
            )
        ),
    )
    with pytest.raises(teller_client.TellerError) as exc:
        await teller_client.TellerClient(TOKEN).get_accounts()
    assert TOKEN not in str(exc.value)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "kind,raw,holder",
    [
        ("depository", "-22.99", "-22.99"),
        ("credit", "22.99", "-22.99"),
        ("credit", "-22.99", "22.99"),
        ("loan", "22.99", "-22.99"),
        ("investment", "22.99", None),
    ],
)
def test_lucid_sign_mapping_keeps_exact_decimal_and_original_value(kind, raw, holder):
    safe = teller_client.account_facts(account(type=kind))
    facts = teller.transaction_facts(transaction(amount=raw), safe)
    assert facts["provider_amount"] == raw and facts["account_holder_amount"] == holder
    acquired = teller.transaction_content(facts)
    model = json.dumps(acquired.structured) + acquired.raw_bytes.decode()
    assert "22.99" in model and "2299" not in model
    assert ACCOUNT not in model and TRANSACTION not in model and "NEVER-STORE" not in model
    assert acquired.text_parts[0].text == "Fixture book purchase"
    assert acquired.meta["processing_policy"] == "local_only"


@pytest.mark.parametrize("value", [22.99, True, "NaN", "Infinity", "1e3", "1,000.00"])
def test_invalid_decimal_does_not_become_financial_fact(value):
    with pytest.raises(teller_client.TellerError):
        teller.transaction_facts(transaction(amount=value), teller_client.account_facts(account()))


async def test_mutable_posting_stable_document_id_and_pending_replacement_retained(monkeypatch):
    row = transaction()

    def handle(req):
        if req.url.path.endswith("transactions"):
            return httpx.Response(200, json=[row])
        return handler(req)

    provider(monkeypatch, handle)
    stream = await new_source()
    await teller.poll_teller_stream(stream)
    async with async_session() as s:
        doc = (await s.scalars(select(Document))).one()
        original_id = doc.id
    await teller.poll_teller_stream(stream)
    async with async_session() as s:
        assert await s.scalar(select(func.count()).select_from(SourceObservation)) == 3
    row.update(status="posted", date="2026-11-21", amount="-23.49")
    await teller.poll_teller_stream(stream)
    async with async_session() as s:
        doc = (await s.scalars(select(Document))).one()
        assert doc.id == original_id and doc.source_meta["status"] == "posted"
        assert await s.scalar(select(func.count()).select_from(SourceObservation)) == 4
    row["id"] = "txn_replacement"
    await teller.poll_teller_stream(stream)
    async with async_session() as s:
        assert await s.scalar(select(func.count()).select_from(Document)) == 2


async def test_partial_account_failure_retains_other_account_progress(monkeypatch):
    def handle(req):
        if SECOND in req.url.path:
            return httpx.Response(503, text=TOKEN)
        return handler(req)

    provider(monkeypatch, handle)
    stream = await new_source([ACCOUNT, SECOND])
    await teller.poll_teller_stream(stream)
    async with async_session() as s:
        saved = await s.get(Stream, stream.id)
        assert saved.cursor["accounts"][ACCOUNT]["checked_before"]
        assert saved.cursor["accounts"][SECOND]["error"] == "unavailable"
        assert saved.consecutive_failures == 1
        assert TOKEN not in json.dumps(saved.cursor)
        assert await s.scalar(select(func.count()).select_from(Document)) == 1
    for _ in range(5):
        await teller.poll_teller_stream(stream)
    async with async_session() as s:
        saved = await s.get(Stream, stream.id)
        assert saved.enabled and saved.consecutive_failures == 6
        assert saved.last_polled_at is not None


async def test_balance_failure_does_not_prevent_transaction_ingest(monkeypatch):
    provider(
        monkeypatch,
        lambda req: httpx.Response(500) if req.url.path.endswith("balances") else handler(req),
    )
    stream = await new_source()
    await teller.poll_teller_stream(stream)
    async with async_session() as s:
        assert await s.scalar(select(func.count()).select_from(Document)) == 1
        saved = await s.get(Stream, stream.id)
        assert saved.cursor["accounts"][ACCOUNT]["balance_error"] == "balance_unavailable"
        assert saved.consecutive_failures == 1


async def test_processing_failure_does_not_advance_account_page(monkeypatch):
    provider(monkeypatch, handler)
    stream = await new_source()
    monkeypatch.setattr(
        teller,
        "upsert_stream_item",
        AsyncMock(side_effect=teller_client.TellerError("processing_failed")),
    )
    await teller.poll_teller_stream(stream)
    async with async_session() as s:
        saved = await s.get(Stream, stream.id)
        assert not saved.cursor["accounts"][ACCOUNT].get("from_id")
        assert not saved.cursor["accounts"][ACCOUNT].get("checked_before")
        assert saved.cursor["accounts"][ACCOUNT]["error"] == "processing_failed"
        assert await s.scalar(select(func.count()).select_from(SourceObservation)) == 3


async def test_bounded_pagination_uses_oldest_id_and_rescans_history(monkeypatch):
    requests = []

    def handle(req):
        requests.append(req)
        if req.url.path.endswith("transactions"):
            if req.url.params.get("from_id"):
                return httpx.Response(200, json=[])
            return httpx.Response(200, json=[transaction(id=f"txn_fixture{i}") for i in range(10)])
        return handler(req)

    provider(monkeypatch, handle)
    stream = await new_source()
    await teller.poll_teller_stream(stream)
    async with async_session() as s:
        saved = await s.get(Stream, stream.id)
        assert saved.cursor["accounts"][ACCOUNT]["from_id"] == "txn_fixture9"
    await teller.poll_teller_stream(stream)
    tx_requests = [r for r in requests if r.url.path.endswith("transactions")]
    assert tx_requests[1].url.params["from_id"] == "txn_fixture9"
    assert all(r.url.params["start_date"] == "2026-11-01" for r in tx_requests)
    async with async_session() as s:
        saved = await s.get(Stream, stream.id)
        assert not saved.cursor["accounts"][ACCOUNT].get("from_id")
        assert saved.cursor["accounts"][ACCOUNT]["checked_before"]


async def test_no_new_accounts_silently_synced_and_local_policy_enforced(monkeypatch):
    calls = []
    provider(monkeypatch, lambda req: calls.append(req) or handler(req))
    stream = await new_source([ACCOUNT])
    from hermione.workers.streams import poll_stream

    await poll_stream(stream_id=str(stream.id))
    assert not any(SECOND in r.url.path for r in calls)
    monkeypatch.setattr(settings, "llm_provider", "openrouter")
    call = AsyncMock()
    monkeypatch.setattr(teller.TellerClient, "get_accounts", call)
    from hermione.ingest.policy import ProcessingPolicyError

    with pytest.raises(ProcessingPolicyError):
        await teller.poll_teller_stream(stream)
    call.assert_not_awaited()


def test_production_requires_valid_mtls_and_configuration_does_not_expose_paths(monkeypatch):
    monkeypatch.setattr(settings, "teller_environment", "production")
    monkeypatch.setattr(settings, "teller_key_path", "/private/fixture/secret.pem")
    with pytest.raises(teller_client.TellerError) as exc:
        teller_client.tls_context()
    assert exc.value.code == "certificate_unavailable"
    assert "/private/fixture/secret.pem" not in str(exc.value)


def test_valid_matching_client_certificate_loaded_and_expired_rejected(tmp_path, monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Teller fixture")])

    def cert(after):
        return (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(datetime.now(UTC) - timedelta(days=2))
            .not_valid_after(after)
            .sign(key, hashes.SHA256())
        )

    key_path = tmp_path / "key.pem"
    cert_path = tmp_path / "cert.pem"
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(
        cert(datetime.now(UTC) + timedelta(days=1)).public_bytes(serialization.Encoding.PEM)
    )
    monkeypatch.setattr(settings, "teller_environment", "development")
    monkeypatch.setattr(settings, "teller_cert_path", str(cert_path))
    monkeypatch.setattr(settings, "teller_key_path", str(key_path))
    assert teller_client.tls_context().verify_mode == ssl.CERT_REQUIRED
    cert_path.write_bytes(
        cert(datetime.now(UTC) - timedelta(days=1)).public_bytes(serialization.Encoding.PEM)
    )
    with pytest.raises(teller_client.TellerError, match="certificate_unavailable"):
        teller_client.tls_context()
