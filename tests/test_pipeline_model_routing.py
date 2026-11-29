"""Model dispatch and financial restrictions at the actual HTTP boundary."""

import asyncio
import json
from dataclasses import replace
from email.message import EmailMessage
from unittest.mock import AsyncMock

import httpx
import pytest

from lucid import llm, model_routing
from lucid.config import settings
from lucid.db import async_session
from lucid.ingest.policy import ProcessingPolicyError, document_context_is_restricted
from lucid.ingest.streams import slack, triage
from lucid.models.knowledge import Document, ModelRoutingSettings, Source, Stream, StreamKind
from lucid.pipeline_models import pipeline_scope
from lucid.query import service as query
from lucid.understanding.registry import ClassSpec
from lucid.understanding.runtime import LocalRuntime, RuntimeFailure
from lucid.understanding.service import model_routes, stage_generations
from lucid.understanding.validation import objects, strict_json


@pytest.fixture
def endpoints(monkeypatch):
    for provider in ("openai", "openrouter", "ollama"):
        monkeypatch.setattr(settings, f"llm_{provider}_api_key", f"{provider}-synthetic")
        monkeypatch.setattr(settings, f"llm_{provider}_model", f"{provider}-model")

    monkeypatch.setattr(settings, "llm_ollama_base_url", "http://127.0.0.1:11434/v1")
    return {name: settings.provider_config(name) for name in ("openai", "openrouter", "ollama")}


async def save(default, overrides):
    async with async_session() as session, session.begin():
        session.add(
            ModelRoutingSettings(
                id=1,
                revision=1,
                global_profile_id=model_routing.pinned(default)["id"],
                overrides={
                    step: model_routing.pinned(cfg)["id"] for step, cfg in overrides.items()
                },
            )
        )


def observe_http(monkeypatch):
    calls = []
    real = httpx.AsyncClient.__init__

    def observe(request):
        payload = json.loads(request.content)
        calls.append(
            (request.url.host, request.url.path, request.headers["Authorization"], payload)
        )
        if request.url.path == "/api/chat":
            return httpx.Response(
                200,
                json={
                    "done": True,
                    "done_reason": "stop",
                    "message": {"content": '{"fixture": []}'},
                },
            )
        return httpx.Response(
            200,
            json={
                "id": "fake",
                "object": "chat.completion",
                "created": 0,
                "model": payload["model"],
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": json.dumps(
                                {
                                    "fixture": [],
                                    "summary": "Fixture summary",
                                    "labels": ["reference"],
                                }
                            ),
                        },
                    }
                ],
            },
        )

    def replace_init(self, *args, **kwargs):
        assert kwargs.get("trust_env") is False and kwargs.get("follow_redirects") is False
        return real(self, *args, **{**kwargs, "transport": httpx.MockTransport(observe)})

    monkeypatch.setattr(httpx.AsyncClient, "__init__", replace_init)
    return calls


async def test_parallel_ordinary_and_financial_dispatch(endpoints, monkeypatch):
    await save(
        endpoints["openai"],
        {
            "document_title": endpoints["openrouter"],
            "email_triage": endpoints["openrouter"],
            "document_summary": endpoints["openrouter"],
            "email_cleanup": endpoints["openai"],
        },
    )
    monkeypatch.setattr("lucid.ingest.policy.local_screen", AsyncMock(return_value=True))
    calls = observe_http(monkeypatch)
    msg = EmailMessage()
    msg["Subject"] = "routine triage"
    msg.set_content("routine")
    await asyncio.gather(
        llm.derive_title("routine title"),
        llm.clean_email_markdown("routine mail"),
        triage._classify(msg),
    )
    await slack._summarize([{"text": "routine slack", "user": "fixture", "ts": "1.0"}])
    with pipeline_scope(local_only=True):
        await asyncio.gather(
            llm.derive_title("PRIVATE-FIXTURE"), llm.summarize("PRIVATE-FIXTURE", force=True)
        )
    assert len(calls) == 6
    hosts = {entry[0] for entry in calls}
    assert hosts == {"openrouter.ai", "api.openai.com", "127.0.0.1"}
    for host, path, auth, payload in calls:
        provider = {
            "openrouter.ai": "openrouter",
            "api.openai.com": "openai",
            "127.0.0.1": "ollama",
        }[host]
        assert auth == f"Bearer {provider}-synthetic" and payload["model"] == f"{provider}-model"
        assert path.endswith("/v1/chat/completions")
        assert ("max_completion_tokens" in payload) == (provider == "openai")
        assert ("max_tokens" in payload) == (provider != "openai")
        assert ("PRIVATE-FIXTURE" in json.dumps(payload)) == (provider == "ollama")


async def test_understanding_routes_and_validated_compatible_transport(endpoints, monkeypatch):
    await save(endpoints["openai"], {"understanding_extraction": endpoints["openrouter"]})
    async with async_session() as session, session.begin():
        ordinary = Source(name="fixture")
        bank = Source(name="plaid")
        session.add_all([ordinary, bank])
        await session.flush()
        doc = Document(source_id=ordinary.id, title="fixture", content_type="text/plain")
        fin = Document(source_id=bank.id, title="fixture", content_type="text/plain")
        session.add_all([doc, fin])
        await session.flush()
        general = await model_routes(session, doc)
        restricted = await model_routes(session, fin)
    assert (
        stage_generations(restricted)["extraction"]
        == stage_generations(
            {
                **general,
                "understanding_extraction": model_routing.native("understanding_extraction"),
            }
        )["extraction"]
    )
    assert stage_generations(general)["extraction"] != stage_generations()["extraction"]
    assert general["understanding_classification"] == model_routing.native(
        "understanding_classification"
    )
    calls = observe_http(monkeypatch)
    spec = ClassSpec("fixture", "Fixture document", "Fixture", ("id",))
    monkeypatch.setattr("lucid.ingest.policy.local_screen", AsyncMock(return_value=True))
    ordinary_runtime = LocalRuntime(routes=general)
    data = await ordinary_runtime.extract("ordinary evidence", spec)
    with pytest.raises(ValueError, match="invalid_class_keys"):
        objects(strict_json(data["message"]["content"]), spec)
    await ordinary_runtime.entity_candidates("ordinary mentions")
    assert [call[0] for call in calls] == ["openrouter.ai", "api.openai.com"]
    for _, path, _, payload in calls:
        assert path.endswith("/v1/chat/completions")
        assert [m["role"] for m in payload["messages"]] == ["system", "user"]
    financial_runtime = LocalRuntime(routes=restricted, local_only=True)
    await financial_runtime.extract("PRIVATE-FIXTURE", spec)
    assert calls[-1][0:2] == ("127.0.0.1", "/api/chat")
    with pytest.raises(RuntimeFailure, match="local_model_required"):
        await LocalRuntime(routes=general, local_only=True).extract("PRIVATE-FIXTURE", spec)
    assert len(calls) == 3


async def test_mixed_sources_and_hosted_embedding_tripwires(endpoints, monkeypatch):
    async with async_session() as session, session.begin():
        source = Source(name="fixture")
        bank = Stream(kind=StreamKind.plaid, url="fixture:bank", title="Fixture")
        session.add_all([source, bank])
        await session.flush()
        ordinary = Document(source_id=source.id, title="ordinary", content_type="text/plain")
        financial = Document(
            source_id=source.id, stream_id=bank.id, title="private", content_type="text/plain"
        )
        session.add_all([ordinary, financial])
        await session.flush()
    assert await document_context_is_restricted([ordinary.id, financial.id])
    assert await document_context_is_restricted([ordinary.id])
    assert not await document_context_is_restricted([ordinary.id], require_clearance=False)
    network = AsyncMock()
    monkeypatch.setattr(query, "embed_query", network)
    monkeypatch.setattr(settings, "embedding_base_url", "https://hosted.invalid/v1")
    for scope in [
        query.QueryScope(stream_kind=StreamKind.plaid),
        query.QueryScope(stream_id=bank.id),
    ]:
        assert await query.search_chunks("PRIVATE-FIXTURE", scope=scope) == []
    from lucid.embed import embed_texts

    with pipeline_scope(local_only=True):
        with pytest.raises(ProcessingPolicyError):
            await embed_texts(["PRIVATE-FIXTURE"])
        with (
            pipeline_scope(routes={"document_title": endpoints["openai"]}),
            pytest.raises(ProcessingPolicyError),
        ):
            await llm.derive_title("PRIVATE-FIXTURE")
        with (
            pipeline_scope(
                routes={"document_title": replace(endpoints["ollama"], model="fixture:cloud")}
            ),
            pytest.raises(ProcessingPolicyError),
        ):
            await llm.derive_title("PRIVATE-FIXTURE")
    network.assert_not_called()


@pytest.mark.parametrize(
    "probability,expected",
    [(0.8, "127.0.0.1"), (None, "127.0.0.1"), (0.45, "127.0.0.1"), (0.05, "api.openai.com")],
)
async def test_unclassified_input_screened_locally_before_any_hosted_http(
    endpoints, monkeypatch, probability, expected
):
    await save(endpoints["openai"], {})
    monkeypatch.setattr(settings, "understanding_enabled", True)
    checks = []

    async def local_post(self, path, payload, *, route, inference=True):
        assert self.local_only and route.name == "ollama" and "127.0.0.1" in route.base_url
        checks.append(path)
        if path == "/api/show":
            return {
                "details": {"format": "gguf"},
                "model_info": {"general.architecture": "fixture", "general.parameter_count": 1},
                "parameters": "num_ctx 8192",
            }
        return {"answers": {"finance": {"noul": probability}}}

    monkeypatch.setattr(LocalRuntime, "post", local_post)
    calls = observe_http(monkeypatch)
    await llm.derive_title("Newly captured unlabelled fixture")
    assert checks == ["/api/show", "/v1/systemone"]
    assert [c[0] for c in calls] == [expected]


async def test_financial_history_stays_private_after_reimport(endpoints):
    from lucid.models.knowledge import UnderstandingRun
    from lucid.understanding.evidence import fingerprint

    async with async_session() as session, session.begin():
        source = Source(name="routine")
        session.add(source)
        await session.flush()
        old, new = fingerprint("old"), fingerprint("new")
        doc = Document(
            source_id=source.id,
            title="fixture",
            content_type="text/plain",
            evidence_generation=new,
        )
        session.add(doc)
        await session.flush()

        def run(generation, decision, probability):
            return UnderstandingRun(
                document_id=doc.id,
                evidence_generation=generation,
                policy_generation=fingerprint("test"),
                status="succeeded",
                report={
                    "classification": {
                        "labels": {
                            "finance": {
                                "decision": decision,
                                "coverage_complete": True,
                                "probability": probability,
                            }
                        }
                    }
                },
            )

        session.add(run(new, "absent", 0.01))
        await session.flush()
        assert not await document_context_is_restricted([doc.id], session=session)
        session.add(run(old, "selected", 0.96))
        await session.flush()
        assert await document_context_is_restricted([doc.id], session=session)


def test_direct_openai_reasoner_parameters(endpoints):
    from lucid.pipeline_models import generation_parameters

    cfg = replace(endpoints["openai"], model="gpt-5-mini")
    assert generation_parameters(cfg, 0.2, 512) == {"max_completion_tokens": 512}


async def test_typed_ask_and_search_screen_before_hosted_inference(endpoints, monkeypatch):
    from lucid.embed import embed_query

    await save(endpoints["openai"], {})
    classifier = AsyncMock(return_value=False)
    monkeypatch.setattr("lucid.ingest.policy.local_screen", classifier)
    monkeypatch.setattr(settings, "embedding_base_url", "https://embedding.invalid/v1")
    calls = observe_http(monkeypatch)
    with pytest.raises(ProcessingPolicyError):
        await embed_query("Typed confidential example")
    assert await query.search_chunks("Typed confidential example") == []
    assert not calls
    await llm.answer("Typed confidential example", [("Synthetic public title", "Ordinary source")])
    assert [call[0] for call in calls] == ["127.0.0.1"]
    assert any("Typed confidential example" in call.args[0] for call in classifier.await_args_list)


async def test_short_derivative_inherits_finance_restriction(endpoints, monkeypatch):
    from lucid.pipeline_models import set_source_input

    await save(endpoints["openai"], {})
    screen = AsyncMock(side_effect=lambda text: "Original private" not in text)
    monkeypatch.setattr("lucid.ingest.policy.local_screen", screen)
    calls = observe_http(monkeypatch)
    with pipeline_scope(new_source=True):
        set_source_input("Original private financial evidence")
        await llm.derive_title("Routine-looking extracted phrase")
        await llm.derive_title("A second generic phrase")
    assert [call[0] for call in calls] == ["127.0.0.1", "127.0.0.1"]
    screen.assert_awaited_once_with("Original private financial evidence")
