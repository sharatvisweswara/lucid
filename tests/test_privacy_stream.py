"""Read-only connector acceptance with fake providers/models and isolated real Postgres."""

import json
import uuid
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from sqlalchemy import func, select, text

from lucid.api.app import app as api
from lucid.config import settings
from lucid.db import async_session
from lucid.ingest.policy import require_processing_policy
from lucid.ingest.streams import privacy
from lucid.llm import SummaryResult
from lucid.models.knowledge import (
    Document,
    DocumentStatus,
    EncryptedSecret,
    EvidenceVersion,
    SourceObservation,
    Stream,
    StreamKind,
)
from lucid.secrets import reveal_encrypted_secret
from lucid.streams import setup
from lucid.streams.observations import latest_observation, store_observation
from lucid.streams.service import create_stream

KEY = "r7gp2N-4eaDeTHgrkh4KvQaM2MQv5c0A6A5jDFR5wJ0="
TOKEN = "private-fixture-api-key"
CARD = "079d1898-65f7-4d66-b0bc-172d2935a5fa"
TX = "764fa5a3-2371-40f0-8cbb-9a2e1230d955"
EVENT = "6a885bcb-89f6-4fcb-a0ce-7f0233ae20a0"
FUNDING = "b0f0d91a-3697-46d8-85f3-20f0a585cbea"
BODY = {"token": TOKEN, "environment": "live", "history_start": "2026-11-01"}


def transaction(**changes):
    row = {
        "token": TX,
        "created": "2026-11-20T12:00:00Z",
        "status": "PENDING",
        "amount": 2500,
        "authorization_amount": 2500,
        "settled_amount": 0,
        "merchant_amount": 2300,
        "merchant_authorization_amount": 2300,
        "merchant_currency": "EUR",
        "acquirer_fee": 0,
        "result": "APPROVED",
        "merchant": {"descriptor": "Fixture Books", "mcc": "5942"},
        "card": {
            "token": CARD,
            "last_four": "1234",
            "memo": "Books",
            "pan": "4111111111111111",
            "cvv": "999",
            "exp_year": "2030",
        },
        "events": [
            {
                "token": EVENT,
                "amount": 2500,
                "type": "AUTHORIZATION",
                "created": "2026-11-20T12:00:00Z",
                "result": "APPROVED",
            }
        ],
        "funding": [{"token": FUNDING, "amount": 2500, "type": "DEPOSITORY_CHECKING"}],
        "extra_secret": TOKEN,
    }
    row.update(changes)
    return row


@pytest.fixture(autouse=True)
def local_models(monkeypatch):
    monkeypatch.setenv("LUCID_ENCRYPTION_KEY", KEY)
    for key, value in {
        "understanding_enabled": False,
        "associations_enabled": False,
        "llm_provider": "ollama",
        "llm_ollama_base_url": "http://127.0.0.1:11434/v1",
        "embedding_base_url": "http://127.0.0.1:11434/v1",
    }.items():
        monkeypatch.setattr(settings, key, value)
    with (
        patch("lucid.ingest.service.embed_texts", new_callable=AsyncMock) as embed,
        patch(
            "lucid.ingest.service.summarize",
            new_callable=AsyncMock,
            return_value=SummaryResult(summary="Fixture card activity.", abstract=None),
        ),
        patch("lucid.ingest.service.derive_title", new_callable=AsyncMock, return_value=None),
        patch("lucid.ingest.service.extract_entities", new_callable=AsyncMock, return_value=[]),
    ):
        embed.side_effect = lambda texts: [[0.1] * 768 for _ in texts]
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

    monkeypatch.setattr(privacy.httpx, "AsyncClient", FixtureClient)


def page(rows, *, number=1, total=1):
    return {"data": rows, "page": number, "total_pages": total}


async def source():
    return await create_stream(
        kind=StreamKind.privacy,
        url=privacy.BASES["live"],
        config={"environment": "live", "history_start": "2026-11-01"},
        secret_value=TOKEN,
    )


async def counts():
    async with async_session() as s:
        return tuple(
            [
                await s.scalar(select(func.count()).select_from(model))
                for model in (Stream, EncryptedSecret, Document, SourceObservation)
            ]
        )


async def test_setup_validates_encrypts_and_atomically_queues(client, monkeypatch):
    requests = []

    def handle(req):
        requests.append(req)
        return httpx.Response(200, json=page([]))

    provider(monkeypatch, handle)
    response = await client.post("/api/streams/privacy", json=BODY)
    assert response.status_code == 200, response.text
    assert response.json()["sync_status"] == "queued"
    assert response.json()["kind"] == "privacy"
    assert TOKEN not in response.text
    assert [(r.method, r.url.path) for r in requests] == [
        ("GET", "/v1/cards"),
        ("GET", "/v1/transactions"),
    ]
    assert all(r.url.host == "api.privacy.com" for r in requests)
    async with async_session() as s:
        stream = await s.get(Stream, uuid.UUID(response.json()["id"]))
        secret = await s.get(EncryptedSecret, stream.secret_id)
        job = (await s.execute(text("SELECT args FROM procrastinate_jobs"))).scalar_one()
        assert secret.ciphertext != TOKEN
        assert job == {"stream_id": str(stream.id)}
    assert await reveal_encrypted_secret(stream.secret_id) == TOKEN
    assert await counts() == (1, 1, 0, 0)


@pytest.mark.parametrize("status", [401, 403, 429, 500, 302])
async def test_validation_failure_never_persists_or_leaks(client, monkeypatch, status):
    provider(
        monkeypatch,
        lambda req: httpx.Response(
            status, text=TOKEN, headers={"location": "https://evil.invalid/?token=" + TOKEN}
        ),
    )
    response = await client.post("/api/streams/privacy", json=BODY)
    assert response.status_code == 400
    assert TOKEN not in response.text
    assert await counts() == (0, 0, 0, 0)


async def test_queue_failure_rolls_back_connection_and_secret(client, monkeypatch):
    provider(monkeypatch, lambda req: httpx.Response(200, json=page([])))
    from lucid.streams.queue import SyncQueueError

    monkeypatch.setattr(
        setup, "enqueue_stream_poll", AsyncMock(side_effect=SyncQueueError("Unavailable"))
    )
    assert (await client.post("/api/streams/privacy", json=BODY)).status_code == 503
    assert await counts() == (0, 0, 0, 0)


@pytest.mark.parametrize(
    "changes",
    [
        {"environment": "https://evil.invalid"},
        {"history_start": "2999-01-01"},
        {"history_start": "2010-01-01"},
        {"token": ""},
        {"base_url": "https://evil.invalid"},
    ],
)
async def test_setup_rejects_invalid_scope_before_io(client, monkeypatch, changes):
    calls = []
    provider(monkeypatch, lambda req: calls.append(req))
    response = await client.post("/api/streams/privacy", json={**BODY, **changes})
    assert response.status_code == 422
    assert not calls
    assert TOKEN not in response.text


def test_typed_facts_keep_amount_roles_and_drop_sensitive_card_fields():
    facts = privacy.transaction_facts(transaction())
    assert facts["authorization_amount"] == 2500
    assert facts["merchant_amount"] == 2300
    assert facts["merchant_currency"] == "EUR"
    assert facts["provider_currency"] is None
    assert facts["funding"][0]["amount"] == 2500
    text = json.dumps(facts)
    for secret in ("4111111111111111", '"cvv"', "extra_secret", TOKEN, "exp_year"):
        assert secret not in text
    acquired = privacy.transaction_content(facts)
    envelope = json.dumps(acquired.structured) + acquired.raw_bytes.decode()
    for identity in (TX, CARD, EVENT, FUNDING):
        assert identity not in envelope
    assert acquired.declared_classes == ("finance",)
    assert acquired.text_parts[0].text == "Fixture Books"
    assert acquired.meta["processing_policy"] == "local_only"


@pytest.mark.parametrize(
    "changes",
    [
        {"amount": 25.5},
        {"amount": True},
        {"token": "not-a-token"},
        {"created": "tomorrow"},
        {"merchant": {"descriptor": {"cvv": "999"}}},
        {"events": [{"token": EVENT, "amount": "2500"}]},
    ],
)
def test_rejects_malformed_provider_fields(changes):
    with pytest.raises(privacy.PrivacyError):
        privacy.transaction_facts(transaction(**changes))


async def test_client_get_only_caps_body_and_never_follows_redirect(monkeypatch):
    calls = []
    provider(monkeypatch, lambda req: calls.append(req) or httpx.Response(200, content=b"x" * 101))
    monkeypatch.setattr(privacy, "MAX_RESPONSE_BYTES", 100)
    c = privacy.PrivacyClient(TOKEN, "live")
    with pytest.raises(privacy.PrivacyError, match="response_too_large"):
        await c.page("cards")
    with pytest.raises(privacy.PrivacyError, match="invalid_configuration"):
        await c.page("cards/" + CARD)
    assert len(calls) == 1 and calls[0].method == "GET"


@pytest.mark.parametrize(
    "body",
    [
        page([], total=2),
        page([], number=2),
        {"data": [], "page": 1, "total_pages": True},
        page([{}] * 11),
    ],
)
async def test_invalid_pagination_does_not_look_complete(monkeypatch, body):
    provider(monkeypatch, lambda req: httpx.Response(200, json=body))
    with pytest.raises(privacy.PrivacyError):
        await privacy.PrivacyClient(TOKEN).page("cards")


async def test_poll_updates_same_document_keeps_versions_and_replays_idempotently(monkeypatch):
    stream = await source()
    current = transaction()
    provider(
        monkeypatch,
        lambda req: httpx.Response(
            200,
            json=page([current] if req.url.path.endswith("transactions") else [current["card"]]),
        ),
    )
    from lucid.workers.streams import poll_stream

    await privacy.poll_privacy_stream(stream)
    async with async_session() as s:
        doc = (await s.scalars(select(Document))).one()
        doc_id = doc.id
        assert doc.status == DocumentStatus.ready
        evidence = await s.scalar(
            select(EvidenceVersion).where(EvidenceVersion.document_id == doc_id)
        )
        assert evidence.payload["source"] == "privacy"
        assert evidence.payload["structured"]["money"]["merchant_current"] == {
            "value": "23.00",
            "currency": "EUR",
        }
    await poll_stream(stream_id=str(stream.id))
    assert await counts() == (1, 1, 1, 2)  # One card and one transaction observation.
    current.update(status="SETTLED", settled_amount=2600, amount=2600)
    await poll_stream(stream_id=str(stream.id))
    async with async_session() as s:
        doc = (await s.scalars(select(Document))).one()
        assert doc.id == doc_id
        assert doc.source_meta["status"] == "SETTLED"
        rows = (
            await s.scalars(
                select(SourceObservation)
                .where(SourceObservation.record_type == "transaction")
                .order_by(SourceObservation.id)
            )
        ).all()
        assert [r.payload["status"] for r in rows] == ["PENDING", "SETTLED"]
        assert all(r.document_id == doc_id for r in rows)
        stream = await s.get(Stream, stream.id)
        assert stream.cursor["history_checked_through"]
        assert stream.last_success_at


async def test_processing_failure_keeps_facts_and_page_for_retry(monkeypatch):
    stream = await source()
    facts = privacy.transaction_facts(transaction())
    fail = AsyncMock(side_effect=privacy.PrivacyError("processing_failed"))
    monkeypatch.setattr(privacy.PrivacyClient, "page", AsyncMock(return_value=([facts], True)))

    # Separate empty cards from transactions.
    async def fetch(self, resource, **kwargs):
        return ([], False) if resource == "cards" else ([facts], True)

    monkeypatch.setattr(privacy.PrivacyClient, "page", fetch)
    monkeypatch.setattr(privacy, "upsert_stream_item", fail)
    await privacy.poll_privacy_stream(stream)
    async with async_session() as s:
        saved = await s.get(Stream, stream.id)
        assert not saved.cursor
        assert saved.consecutive_failures == 1
    assert (await latest_observation(stream.id, "transaction", TX)).payload == facts


async def test_observation_before_document_crash_does_not_skip_new_version(monkeypatch):
    stream = await source()
    first = privacy.transaction_facts(transaction())
    await privacy._save_transaction(stream, first)
    second = privacy.transaction_facts(transaction(status="SETTLED", settled_amount=2600))
    # Reproduce failure after observation commit, before updating an old ready document.
    await store_observation(stream.id, "transaction", TX, second)
    await privacy._save_transaction(stream, second)
    async with async_session() as s:
        doc = (await s.scalars(select(Document))).one()
        assert doc.source_meta["status"] == "SETTLED"
    row = await latest_observation(stream.id, "transaction", TX)
    assert row.document_id == doc.id


async def test_cursor_continuation_full_rescan_and_empty_pages(monkeypatch):
    stream = await source()
    requests = []

    def handle(req):
        requests.append(req)
        number = int(req.url.params["page"])
        if req.url.path.endswith("cards"):
            return httpx.Response(200, json=page([]))
        return httpx.Response(
            200, json=page([transaction()] if number == 1 else [], number=number, total=2)
        )

    provider(monkeypatch, handle)
    await privacy.poll_privacy_stream(stream)
    async with async_session() as s:
        refreshed = await s.get(Stream, stream.id)
        assert refreshed.cursor["transaction_page"] == 2
        assert "history_checked_through" not in refreshed.cursor
    await privacy.poll_privacy_stream(stream)  # Reloads cursor despite stale Stream instance.
    async with async_session() as s:
        refreshed = await s.get(Stream, stream.id)
        assert refreshed.cursor["transaction_page"] == 1
        assert "scan_end" not in refreshed.cursor
    tx_requests = [r for r in requests if r.url.path.endswith("transactions")]
    assert [r.url.params["page"] for r in tx_requests] == ["1", "2"]
    assert all(r.url.params["begin"] == "2026-11-01" for r in tx_requests)


async def test_rate_limit_retains_progress_and_auth_disables(monkeypatch):
    stream = await source()
    calls = []
    provider(
        monkeypatch,
        lambda req: (
            calls.append(req) or httpx.Response(429, headers={"retry-after": "120"}, text=TOKEN)
        ),
    )
    await privacy.poll_privacy_stream(stream)
    await privacy.poll_privacy_stream(stream)
    assert len(calls) == 1
    async with async_session() as s:
        saved = await s.get(Stream, stream.id)
        assert saved.enabled and saved.consecutive_failures == 0
        saved.cursor = {}
        await s.commit()

    # Replace transport after resetting the persisted backoff.
    async def denied(self, resource, **kw):
        raise privacy.PrivacyError("authentication")

    monkeypatch.setattr(privacy.PrivacyClient, "page", denied)
    await privacy.poll_privacy_stream(stream)
    async with async_session() as s:
        saved = await s.get(Stream, stream.id)
        assert not saved.enabled
        assert TOKEN not in (saved.last_error or "")


async def test_local_policy_blocks_before_provider_or_pipeline_io(client, monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "openrouter")
    # A hosted default is valid for other inputs, but no finance operation may
    # start without a separately usable local route.
    monkeypatch.setattr(settings, "llm_ollama_base_url", "https://hosted.invalid/v1")
    fetch = AsyncMock()
    monkeypatch.setattr(privacy.PrivacyClient, "page", fetch)
    response = await client.post("/api/streams/privacy", json=BODY)
    assert response.status_code == 400 and "local model" in response.text
    fetch.assert_not_awaited()
    from lucid.ingest.service import ingest_and_process

    document_id, status = await ingest_and_process(
        privacy.transaction_content(privacy.transaction_facts(transaction())), "privacy"
    )
    assert status == DocumentStatus.failed
    assert document_id


@pytest.mark.parametrize(
    "endpoint", ["https://openrouter.ai/api/v1", "http://0.0.0.0:11434", "https://example.org/v1"]
)
def test_local_policy_rejects_hosted_embedding(endpoint, monkeypatch):
    monkeypatch.setattr(settings, "embedding_base_url", endpoint)
    with pytest.raises(ValueError, match="local model"):
        require_processing_policy({"processing_policy": "local_only"})


async def test_generic_observations_preserve_reversion_and_connection_scope():
    stream = await source()
    a = await store_observation(stream.id, "example", TX, {"status": "a"})
    assert (await store_observation(stream.id, "example", TX, {"status": "a"})).id == a.id
    b = await store_observation(stream.id, "example", TX, {"status": "b"})
    c = await store_observation(stream.id, "example", TX, {"status": "a"})
    assert a.id < b.id < c.id


async def test_hosted_answer_and_chat_tools_cannot_disclose_local_only_documents(monkeypatch):
    from types import SimpleNamespace

    from lucid.chat.tools import ToolEvidenceCollector, build_tools
    from lucid.ingest.policy import ProcessingPolicyError, require_document_context
    from lucid.query import service as query

    stream = await source()
    await privacy._save_transaction(stream, privacy.transaction_facts(transaction()))
    async with async_session() as s:
        doc = (await s.scalars(select(Document))).one()
    monkeypatch.setattr(settings, "llm_provider", "openrouter")
    monkeypatch.setattr(settings, "llm_openrouter_model", "fixture/model")
    monkeypatch.setattr(settings, "llm_openrouter_api_key", "test-only-key")
    with pytest.raises(ProcessingPolicyError):
        await require_document_context([doc.id], settings.llm_provider_config)
    llm = AsyncMock()
    monkeypatch.setattr("lucid.llm.answer", llm)
    monkeypatch.setattr(
        query,
        "search_chunks",
        AsyncMock(
            return_value=[
                SimpleNamespace(
                    document_id=doc.id,
                    title=doc.title,
                    content="Fixture private activity",
                )
            ]
        ),
    )
    with pytest.raises(ProcessingPolicyError):
        await query.answer("Find my purchases")
    llm.assert_not_awaited()
    collector = ToolEvidenceCollector()
    tools = {fn.__name__: fn for fn in build_tools(collector)}
    with pytest.raises(ProcessingPolicyError):
        await tools["open_document"](str(doc.id))
    assert collector.document_ids == []
    # Read-only corpus APIs still work without invoking any model.
    from lucid.docs.service import get_document

    assert (await get_document(doc.id)).document_id == doc.id
    from lucid.chat.agent import ChatAgentMessage, stream_chat_turn

    with pytest.raises(ProcessingPolicyError):
        async for _ in stream_chat_turn(
            conversation_id="fixture",
            messages=[
                ChatAgentMessage(
                    role="assistant",
                    content="Private prior answer",
                    source_document_ids=(str(doc.id),),
                ),
                ChatAgentMessage(role="user", content="Continue"),
            ],
        ):
            pytest.fail("Hosted chat started before checking previous source context")


@pytest.mark.parametrize(
    "currency,amount,formatted",
    [
        ("EUR", 2300, "EUR 23.00"),
        ("JPY", 2300, "JPY 2300"),
        ("KWD", -2300, "KWD -2.300"),
        ("ZZZ", 2300, "2300 minor units (ZZZ)"),
    ],
)
def test_exact_currency_display_does_not_assume_two_decimals(currency, amount, formatted):
    facts = privacy.transaction_facts(
        transaction(merchant_currency=currency, merchant_amount=amount)
    )
    acquired = privacy.transaction_content(facts)
    assert formatted in acquired.raw_bytes.decode()
    assert acquired.structured["money"]["authorization"]["currency"] is None
    assert acquired.structured["money"]["authorization"]["value"] is None
    assert "minor_units" not in json.dumps(acquired.structured)
    assert all("amount" not in event for event in acquired.structured["events"])


@pytest.mark.parametrize("minor,expected", [(2299, "22.99"), (4385, "43.85"), (-2299, "-22.99")])
def test_model_input_contains_decimal_money_without_raw_cents(minor, expected):
    facts = privacy.transaction_facts(
        transaction(
            merchant_amount=minor,
            merchant_authorization_amount=minor,
            merchant_currency="USD",
            amount=minor,
            authorization_amount=minor,
            settled_amount=minor,
            events=[
                {"token": EVENT, "amount": abs(minor), "type": "CLEARING", "result": "APPROVED"}
            ],
        )
    )
    from lucid.ingest.normalize import NormalizedDocument
    from lucid.understanding.evidence import build_envelope

    acquired = privacy.transaction_content(facts)
    env = build_envelope(
        acquired, NormalizedDocument(acquired.raw_bytes.decode(), None), source="privacy"
    )
    assert f'"value": "{expected}"' in env.analysis_text
    assert str(abs(minor)) not in env.analysis_text
    assert facts["merchant_amount"] == minor  # Provider facts remain exact integers.


async def test_adapter_revision_refreshes_ready_document_without_new_provider_version():
    stream = await source()
    facts = privacy.transaction_facts(transaction())
    await privacy._save_transaction(stream, facts)
    async with async_session() as s:
        doc = (await s.scalars(select(Document))).one()
        doc_id = doc.id
        doc.source_meta = {**doc.source_meta, "normalization_revision": "old"}
        await s.commit()
    await privacy._save_transaction(stream, facts)
    async with async_session() as s:
        doc = await s.get(Document, doc_id)
        assert doc.source_meta["normalization_revision"] == privacy.NORMALIZATION_REVISION
        assert await s.scalar(select(func.count()).select_from(SourceObservation)) == 1


async def test_native_worker_consumes_initial_poll_and_activity_is_visible(client, monkeypatch):
    import os

    import procrastinate

    from lucid.workers.streams import poll_stream

    provider(
        monkeypatch,
        lambda req: httpx.Response(
            200, json=page([transaction()] if req.url.path.endswith("transactions") else [])
        ),
    )
    response = await client.post("/api/streams/privacy", json=BODY)
    assert response.status_code == 200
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
    async with async_session() as s:
        assert await s.scalar(select(func.count()).select_from(Document)) == 1
        assert await s.scalar(text("SELECT count(*) FROM procrastinate_jobs")) == 0
    listing = await client.get("/api/streams")
    body = listing.json()[0]
    assert body["sync_coverage"]["history_start"] == "2026-11-01"
    assert body["sync_coverage"]["checked_before"]
    assert TOKEN not in listing.text
    from lucid.models.knowledge import ActivityEvent

    async with async_session() as s:
        events = (await s.scalars(select(ActivityEvent))).all()
        assert any(e.stage == "poll" and e.status == "running" for e in events)
        assert any(
            e.category == "sync" and e.stage == "result" and e.status == "succeeded"
            for e in events
        )
        assert TOKEN not in json.dumps(
            [
                {
                    "counts": e.counts,
                    "source_name": e.source_name,
                    "document_title": e.document_title,
                }
                for e in events
            ]
        )
