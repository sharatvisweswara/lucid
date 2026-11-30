"""Synthetic provider catalogs and transport bindings; no external model requests."""

import json
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
from openai import APIStatusError

from lucid import model_routing as routing
from lucid.api.app import app
from lucid.chat import turns
from lucid.chat.agent import _build_model
from lucid.config import Settings, settings
from lucid.db import async_session
from lucid.models.knowledge import ChatConversation, Stream, StreamKind
from lucid.schedules import profiles, service
from lucid.schedules.schemas import Definition


@pytest.fixture
def catalog(monkeypatch):
    monkeypatch.setattr(settings, "llm_openrouter_api_key", "synthetic-router-only")
    monkeypatch.setattr(settings, "llm_openrouter_model", "vendor/one")
    monkeypatch.setattr(settings, "llm_openai_api_key", "synthetic-openai-only")
    monkeypatch.setattr(settings, "llm_openai_model", "direct-default")
    monkeypatch.setattr(settings, "llm_openai_models", ["direct-second"])
    monkeypatch.setattr(settings, "llm_ollama_model", "local-model")
    monkeypatch.setattr(settings, "llm_ollama_base_url", "http://127.0.0.1:12340/v1")
    monkeypatch.setattr(settings, "understanding_base_url", "http://127.0.0.1:12340")

    async def list_models(cfg, *, decisions=False):
        if decisions:
            return {"openai/gpt-6-luna-decisions"}
        if cfg.name == "openai":
            return {"direct-default", "direct-second", "unapproved"}
        if cfg.name == "openrouter":
            return {"vendor/one", "vendor/discovered"}
        return {
            "local-model",
            "local-discovered",
            settings.understanding_classifier_model,
            settings.understanding_extractor_model,
        }

    monkeypatch.setattr(profiles, "advertised_models", list_models)
    monkeypatch.setattr(
        profiles,
        "CURATED",
        {
            "ollama": ("local-discovered", "local-model", "uninstalled-local"),
            "openrouter": ("vendor/one", "vendor/discovered", "vendor/other"),
            "openai": ("direct-default", "direct-second", "direct-third"),
        },
    )
    from unittest.mock import AsyncMock

    monkeypatch.setattr(profiles, "verified_local_role", AsyncMock(return_value=True))


async def test_persisted_routes_and_public_catalog(catalog):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://fixture"
    ) as c:
        first = (await c.get("/api/model-settings")).json()
        assert "synthetic-router-only" not in json.dumps(first)
        assert "synthetic-openai-only" not in json.dumps(first)
        ids = {p["model"]: p["id"] for p in first["profiles"]}
        assert "unapproved" not in ids and "vendor/discovered" in ids
        await c.patch(
            "/api/model-settings",
            json={
                "revision": 0,
                "global_profile_id": ids["vendor/discovered"],
                "overrides": {"chat": ids["direct-second"], "schedules": ids["local-model"]},
            },
        )
        assert (await routing.resolve_step("chat")).name == "openai"
        assert (await routing.resolve_step("document_summary")).model == "vendor/discovered"
        assert (await routing.resolve_step("schedules")).model == "local-model"
        assert routing.local(await routing.resolve_step("document_summary", local_only=True))
        classifier = await routing.resolve_step("understanding_classification")
        assert (
            routing.local(classifier)
            and classifier.model == settings.understanding_classifier_model
        )
        assert (
            await c.patch(
                "/api/model-settings",
                json={
                    "revision": 1,
                    "overrides": {"understanding_classification": ids["vendor/one"]},
                },
            )
        ).status_code == 422
        assert (
            await c.patch("/api/model-settings", json={"revision": 0, "overrides": {"chat": None}})
        ).status_code == 409
        opened = await turns.create_turn(
            conversation_id=None, content="Synthetic note", idempotency_key=str(uuid4())
        )
        explicit = await turns.create_turn(
            conversation_id=None,
            content="Fictional",
            idempotency_key=str(uuid4()),
            profile_id=ids["vendor/one"],
        )
        assert (
            opened.conversation.profile_id == ids["direct-second"]
            and explicit.conversation.profile_id == ids["vendor/one"]
        )
        assert (
            await c.patch(
                "/api/model-settings",
                json={
                    "revision": 1,
                    "global_profile_id": ids["local-model"],
                    "overrides": {"chat": None},
                },
            )
        ).status_code == 200
        assert routing.local(await routing.resolve_step("chat"))
        async with async_session() as db:
            saved = await db.get(ChatConversation, opened.conversation.id)
            assert routing.resolve_snapshot(saved.model_profile).name == "openai"
        with pytest.raises(turns.ChatTurnConflict):
            await turns.create_turn(
                conversation_id=opened.conversation.id,
                content="Different model",
                idempotency_key=str(uuid4()),
                profile_id=ids["vendor/one"],
            )


async def test_default_schedule_resolves_each_occurrence_then_pins(catalog):
    async with async_session() as db, db.begin():
        stream = Stream(
            kind=StreamKind.email, title="Synthetic mailbox", url="imap://example.invalid"
        )
        db.add(stream)
        await db.flush()
        definition = Definition(
            name="Fixture",
            prompt="Summarize synthetic sources",
            cron="0 8 * * *",
            timezone="UTC",
            profile_id="default",
            scope={"stream_ids": [stream.id], "time_basis": "captured"},
            window="previous_day",
            allow_hosted=True,
        )
        spec = await service.definition_snapshot(db, definition)
        first = await service.new_run(db, spec, datetime.now(UTC), "manual", key=str(uuid4()))
        row = await routing.preferences(db, lock=True)
        row.overrides = {"schedules": routing.pinned(settings.provider_config("openrouter"))["id"]}
        await db.flush()
        second = await service.new_run(db, spec, datetime.now(UTC), "manual", key=str(uuid4()))
        assert (
            first.snapshot["profile"]["local"]
            and second.snapshot["profile"]["provider"] == "openrouter"
        )
        assert first.snapshot["profile_id"] != second.snapshot["profile_id"]
        assert (
            await db.get(ChatConversation, second.conversation_id)
        ).model_profile == second.snapshot["profile"]


@pytest.mark.parametrize(
    "provider,host,key",
    [
        ("openrouter", "openrouter.ai", "synthetic-router-only"),
        ("openai", "api.openai.com", "synthetic-openai-only"),
    ],
)
async def test_chat_transport_uses_only_selected_host_and_key(catalog, provider, host, key):
    calls = []

    async def serve(req):
        calls.append((req.url.host, req.headers["Authorization"]))
        return httpx.Response(
            302, headers={"Location": "https://elsewhere.invalid/v1/chat/completions"}
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(serve), follow_redirects=False, trust_env=False
    ) as wire:
        adapter = _build_model(settings.provider_config(provider), wire)
        with pytest.raises(APIStatusError):
            await adapter.get_async_client().chat.completions.create(
                model=adapter.id, messages=[{"role": "user", "content": "Synthetic ping"}]
            )
    assert calls == [(host, "Bearer " + key)]


def test_cross_endpoint_key_is_never_inherited(catalog):
    cfg = Settings(
        _env_file=None,
        llm_provider="openrouter",
        llm_openrouter_api_key="synthetic-r",
        llm_openrouter_model="vendor/a",
        chat_llm_base_url="https://api.openai.com/v1",
        llm_openai_api_key="synthetic-o",
        chat_llm_model="direct",
    )
    assert (
        cfg.chat_llm_provider_config.name == "openai"
        and cfg.chat_llm_provider_config.api_key == "synthetic-o"
    )
    cfg.chat_llm_api_key = cfg.llm_openrouter_api_key
    with pytest.raises(ValueError, match="own HTTPS"):
        _ = cfg.chat_llm_provider_config
    cfg.chat_llm_api_key = None
    cfg.llm_openai_api_key = ""
    assert not cfg.chat_llm_provider_config.api_key
    cfg.llm_openrouter_base_url = "https://elsewhere.invalid/v1"
    with pytest.raises(ValueError, match="own HTTPS"):
        _ = cfg.llm_provider_config


async def test_hosted_chat_screens_typed_text_before_sending(catalog, monkeypatch):
    from unittest.mock import AsyncMock

    from lucid.chat.agent import ChatAgentMessage, _stream_chat_turn_unlocked
    from lucid.ingest.policy import ProcessingPolicyError

    screened = AsyncMock(return_value=False)
    monkeypatch.setattr("lucid.ingest.policy.local_screen", screened)
    outbound = AsyncMock(side_effect=AssertionError("No model request allowed"))
    monkeypatch.setattr("lucid.chat.agent._build_model", outbound)
    cfg = settings.provider_config("openrouter")
    with pytest.raises(ProcessingPolicyError, match="local model"):
        async for _ in _stream_chat_turn_unlocked(
            provider=cfg,
            transport=None,
            conversation_id=str(uuid4()),
            messages=[ChatAgentMessage(role="user", content="A fabricated account statement")],
        ):
            pytest.fail("The blocked run emitted a response")
    assert "fabricated account statement" in screened.await_args.args[0]
    outbound.assert_not_called()


async def test_hosted_schedule_checks_custom_text_before_model(catalog, monkeypatch):
    from unittest.mock import AsyncMock

    from lucid.schedules import execution

    choice = routing.pinned(settings.provider_config("openai"))
    snap = {"profile": choice, "prompt": "My synthetic private instructions", "allow_hosted": True}
    manifest = {
        "records": [
            {"id": "1", "title": "Fiction", "date": "2026-01-01", "excerpt": "Cleared sample"}
        ],
        "pairs": [],
        "captured_at": "test",
        "coverage": {},
    }
    monkeypatch.setattr(execution.evidence, "check_access", AsyncMock(return_value=False))
    monkeypatch.setattr(execution, "summary", lambda *_: "synthetic coverage")
    monkeypatch.setattr("lucid.ingest.policy.local_screen", AsyncMock(return_value=False))
    probe = AsyncMock(side_effect=AssertionError("No hosted probe for a disallowed request"))
    monkeypatch.setattr(execution, "require_available", probe)
    dispatch = AsyncMock()
    with pytest.raises(profiles.ScheduleExecutionError, match="local_model_required"):
        await execution.answer(
            snap, manifest, [{"role": "user", "content": "A pasted bank statement"}], dispatch
        )
    probe.assert_not_called()
    dispatch.assert_not_called()


def test_fresh_global_and_migrated_native_role_defaults(monkeypatch):
    from types import SimpleNamespace

    fresh = Settings(
        _env_file=None,
        llm_provider="openai",
        llm_openai_model="direct",
        llm_openai_api_key="fixture-value-only",
    )
    monkeypatch.setattr(routing, "settings", fresh)
    upgraded = SimpleNamespace(preserve_native_defaults=True, global_profile_id=None, overrides={})
    assert (
        routing.selected("understanding_extraction", None).model
        == fresh.understanding_extractor_model
    )
    assert (
        routing.selected("understanding_extraction", upgraded).model
        == fresh.understanding_extractor_model
    )
    upgraded.global_profile_id = routing.pinned(fresh.provider_config("openai"))["id"]
    assert (
        routing.selected("understanding_extraction", upgraded).model
        == fresh.understanding_extractor_model
    )
    assert (
        routing.selected("understanding_classification", upgraded).model
        == fresh.understanding_classifier_model
    )


async def test_hosted_tool_checks_rendered_metadata(catalog, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from lucid.chat import tools
    from lucid.ingest.policy import ProcessingPolicyError

    key = uuid4()
    row = SimpleNamespace(
        document_id=key,
        title="Project",
        score=1,
        summary="Notes",
        source_meta={"private_fixture": "Synthetic check payable"},
    )
    monkeypatch.setattr(tools, "search", AsyncMock(return_value=[row]))
    monkeypatch.setattr(tools, "document_generations", AsyncMock(return_value={str(key): "one"}))
    monkeypatch.setattr("lucid.ingest.policy.require_document_context", AsyncMock())
    screen = AsyncMock(return_value=False)
    monkeypatch.setattr("lucid.ingest.policy.local_screen", screen)
    call = tools.build_tools(tools.ToolEvidenceCollector(), settings.provider_config("openai"))[1]
    with pytest.raises(ProcessingPolicyError, match="local model"):
        await call("find notes")
    assert "Synthetic check payable" in screen.await_args.args[0]


def test_historical_mixed_generations_and_graph_origins_stay_protected():
    from types import SimpleNamespace

    from lucid.chat.service import _agent_message

    a, b = str(uuid4()), str(uuid4())
    traces = [
        {
            "tool_name": "related_documents",
            "arguments": {"document_id": a},
            "returned_document_ids": [b],
            "evidence_generations": {a: "first", b: "other"},
        },
        {
            "tool_name": "open_document",
            "arguments": {"document_id": a},
            "returned_document_ids": [a],
            "evidence_generations": {a: "replacement"},
        },
    ]
    message = _agent_message(
        SimpleNamespace(citations=[], tool_trace=traces, role="assistant", content="Synthetic")
    )
    assert set(message.source_document_ids) == {a, b}
    assert message.evidence_generations == {a: None, b: "other"}


@pytest.mark.parametrize(
    "item, provider, expected",
    [
        (
            {"id": "vendor/chat-model", "architecture": {"output_modalities": ["text"]}},
            "openrouter",
            True,
        ),
        (
            {"id": "vendor/painter", "architecture": {"output_modalities": ["image"]}},
            "openrouter",
            False,
        ),
        ({"id": "text-embedding-3-large"}, "openai", False),
        ({"id": "gpt-image-1"}, "openai", False),
        ({"id": "gpt-5"}, "openai", True),
        ({"id": "my-local-alias"}, "ollama", True),
    ],
)
def test_text_catalog_only_offers_compatible_families(item, provider, expected):
    assert profiles.text_model(item, provider) is expected


async def test_local_alias_refusal_precedes_chat_and_scheduled_dispatch(catalog, monkeypatch):
    from unittest.mock import AsyncMock

    from lucid.chat.agent import ChatAgentMessage, _stream_chat_turn_unlocked
    from lucid.ingest.policy import ProcessingPolicyError

    route = settings.provider_config("ollama")
    attest = AsyncMock(side_effect=ProcessingPolicyError("Model locality was not confirmed."))
    monkeypatch.setattr("lucid.ingest.policy.attest_local_model", attest)
    client = AsyncMock(side_effect=AssertionError("No inference allowed"))
    monkeypatch.setattr("lucid.chat.agent._build_model", client)
    with pytest.raises(ProcessingPolicyError, match="locality"):
        async for _ in _stream_chat_turn_unlocked(
            provider=route,
            transport=None,
            conversation_id=str(uuid4()),
            messages=[ChatAgentMessage(role="user", content="Private fixture")],
        ):
            pytest.fail("Unexpected output")
    with pytest.raises(profiles.ScheduleExecutionError, match="local_model_required"):
        await profiles.require_available(route)
    assert attest.await_count == 2
    client.assert_not_called()


async def test_curated_tiers_bound_an_oversized_catalog_and_keep_legacy_pins(catalog, monkeypatch):
    from unittest.mock import AsyncMock

    from lucid.models.knowledge import AISchedule
    from lucid.schedules.profiles import CURATED

    # A previously discovered arbitrary model, outside all nine new slots.
    cfg = settings.provider_config("openrouter")
    legacy = "route:" + routing.route_key(cfg) + ":vendor/old"
    old = routing.public(routing.resolve_id(legacy), legacy)
    async with async_session() as db, db.begin():
        prefs = await routing.preferences(db, lock=True)
        prefs.global_profile_id = legacy
        db.add(
            AISchedule(
                id=uuid4(),
                revision=1,
                enabled=False,
                archived=False,
                definition={"profile_id": legacy, "profile": old},
            )
        )
    universe = {f"vendor/unrelated-{n}" for n in range(1200)} | {"vendor/old"}
    universe.update(model for options in CURATED.values() for model in options)
    monkeypatch.setattr(profiles, "advertised_models", AsyncMock(return_value=universe))
    rows = await profiles.list_profiles()
    assert [p["model"] for p in rows if p["role"] == "general"] == [
        model for options in CURATED.values() for model in options
    ]
    assert [p["tier"] for p in rows if p["role"] == "general"] == ["small", "medium", "large"] * 3
    assert all("unrelated-" not in p["model"] for p in rows)
    assert next(p for p in rows if p["id"] == legacy)["current_only"]
    assert next(p for p in rows if p["model"] == "direct-third")["status"] == "restricted"
    assert (
        next(p for p in rows if p["model"] == settings.understanding_classifier_model)["role"]
        == "decision"
    )
    assert routing.resolve_snapshot(old).model == "vendor/old"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://fixture"
    ) as c:
        choices = (await c.get("/api/model-settings")).json()
        specialist = next(s for s in choices["steps"] if s["id"] == routing.CLASSIFIER)
        assert specialist["eligible_profile_ids"] and all(
            p["role"] == "decision" for p in rows if p["id"] in specialist["eligible_profile_ids"]
        )
        assert choices["global_profile_id"] == legacy
        assert (
            await c.patch(
                "/api/model-settings",
                json={"revision": 0, "global_profile_id": specialist["eligible_profile_ids"][0]},
            )
        ).status_code == 422


async def test_new_role_defaults_and_scope_integrity(catalog, monkeypatch):
    from unittest.mock import AsyncMock

    from lucid.understanding import hosted_decisions
    from lucid.understanding.registry import definitions

    all_ids = {model for options in profiles.CURATED.values() for model in options}
    all_ids.update(
        cfg.model for role in routing.ROLE_STEPS for cfg in routing.specialist_routes(role)
    )
    monkeypatch.setattr(settings, "llm_openai_models", [])
    monkeypatch.setattr(profiles, "advertised_models", AsyncMock(return_value=all_ids))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://fixture"
    ) as c:
        state = (await c.get("/api/model-settings")).json()
        by_model = {p["model"]: p for p in state["profiles"]}
        local = by_model["lucid-tev-8k"]["id"]
        extractor = by_model[settings.understanding_extractor_model]["id"]
        old = by_model["vendor/one"]["id"]
        assert all(
            by_model[m]["status"] == "manual_consent_required"
            for m in routing.HOSTED_DECISIONS.values()
        )
        assert (
            await c.patch(
                "/api/model-settings",
                json={
                    "revision": 0,
                    "role_defaults": {"decision": local, "extraction": extractor},
                },
            )
        ).status_code == 200
        assert (await routing.resolve_step(routing.CLASSIFIER)).model == "lucid-tev-8k"
        for role, target in [
            ("decision", extractor),
            ("extraction", local),
            ("extraction", old),
            ("decision", by_model["gpt-6-luna"]["id"]),
        ]:
            assert (
                await c.patch(
                    "/api/model-settings", json={"revision": 1, "role_defaults": {role: target}}
                )
            ).status_code == 422
        async with async_session() as db, db.begin():
            prefs = await routing.preferences(db, lock=True)
            prefs.overrides = {"understanding_entities": old, "entity_extraction": old}
        state = (await c.get("/api/model-settings")).json()
        assert "entity_extraction" not in {s["id"] for s in state["steps"]}
        assert (
            await c.patch(
                "/api/model-settings",
                json={"revision": state["revision"], "overrides": {"entity_extraction": None}},
            )
        ).status_code == 422
        async with async_session() as db:
            assert (await routing.preferences(db)).overrides["entity_extraction"] == old
        step = next(s for s in state["steps"] if s["id"] == "understanding_entities")
        assert (
            step["inactive_override"]
            and step["effective_profile_id"] == extractor
            and step["profile_id"] == old
        )
        assert all(
            p["role"] in ("legacy", "general")
            for p in (await c.get("/api/schedules/profiles")).json()["items"]
        )
        with pytest.raises(ValueError):
            await routing.new_general_profile(extractor)
        with pytest.raises(ValueError):
            await routing.new_general_profile(
                "route:" + routing.route_key(settings.provider_config("openrouter")) + ":untracked"
            )
    spec = definitions()["finance"]
    for provider, model in routing.HOSTED_DECISIONS.items():
        path, body = hosted_decisions.decision_request(provider, model, "Fictional sample", [spec])
        assert body["model"] == model and path in {"/v1/decisions", "/api/alpha/decisions"}
        response = (
            {"answers": [{"type": "predicate", "name": spec.id, "probability": 0.72}]}
            if provider == "openai"
            else {"answers": {spec.id: {"type": "noul", "noul": 0.72}}}
        )
        assert hosted_decisions.decision_probabilities(provider, response, [spec]) == {
            spec.id: 0.72
        }
        bad = (
            {"answers": [{"type": "refusal", "name": spec.id}]}
            if provider == "openai"
            else {"answers": {spec.id: {"type": "noul", "noul": True}}}
        )
        assert hosted_decisions.decision_probabilities(provider, bad, [spec]) == {spec.id: None}


def test_direct_general_tool_route_sets_nonreasoning(catalog):
    from dataclasses import replace

    assert (
        _build_model(
            replace(settings.provider_config("openai"), model="gpt-5.6-luna")
        ).reasoning_effort
        == "none"
    )


def test_native_role_capabilities_cannot_be_inferred_from_model_names():
    from lucid.ingest.policy import ProcessingPolicyError, verify_model_role

    meta = {
        "capabilities": ["completion", "tools"],
        "parameters": "num_ctx 8192",
        "template": "chat",
    }
    verify_model_role(meta, "general")
    for role in ("decision", "extraction"):
        with pytest.raises(ProcessingPolicyError):
            verify_model_role(meta, role)
    with pytest.raises(ProcessingPolicyError):
        verify_model_role({"capabilities": "decision", "parameters": "num_ctx 8192"}, "decision")
    verify_model_role({**meta, "capabilities": ["decision"]}, "decision")
    verify_model_role({**meta, "template": '"template" followed by "instructions"'}, "extraction")


def test_uncalibrated_alternate_classifier_cannot_clear_financial_data():
    from lucid.ingest.policy import finance_clearance

    label = {"decision": "absent", "probability": 0.01, "coverage_complete": True}
    assert finance_clearance(label)
    assert not finance_clearance({**label, "calibration": "provisional_0.5"})
