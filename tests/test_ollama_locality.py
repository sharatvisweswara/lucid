"""Exercise real metadata HTTP and prove that forwarded aliases never receive source content."""

import json
from dataclasses import replace

import httpx
import pytest

from lucid import llm
from lucid.config import settings
from lucid.embed import embed_texts
from lucid.ingest.policy import ProcessingPolicyError, attest_local_model
from lucid.pipeline_models import pipeline_scope
from lucid.understanding.registry import definitions
from lucid.understanding.runtime import LocalRuntime, RuntimeFailure


def metadata(fmt="gguf"):
    return {
        "details": {"format": fmt},
        "model_info": {"general.architecture": "fixture", "general.parameter_count": 123456},
        "capabilities": ["decision"],
        "parameters": "num_ctx 8192",
    }


def intercept(monkeypatch, value, *, status=200):
    calls = []

    def handle(request):
        payload = json.loads(request.content)
        calls.append((request.url.path, payload, request.headers.get("Authorization")))
        return httpx.Response(status, json=value)

    initialize = httpx.AsyncClient.__init__

    def install(self, *args, **kwargs):
        assert kwargs.get("trust_env") is False and kwargs.get("follow_redirects") is False
        return initialize(self, *args, **{**kwargs, "transport": httpx.MockTransport(handle)})

    monkeypatch.setattr(httpx.AsyncClient, "__init__", install)
    return calls


@pytest.mark.parametrize("fmt", ["gguf", "safetensors"])
async def test_local_weight_header(monkeypatch, fmt):
    cfg = replace(settings.provider_config("ollama"), model="innocuous-alias")
    calls = intercept(monkeypatch, metadata(fmt))
    await attest_local_model(cfg)
    assert calls == [("/api/show", {"model": cfg.model}, "Bearer " + cfg.api_key)]


async def test_keyless_shadow_metadata_omits_authorization(monkeypatch):
    cfg = replace(settings.provider_config("ollama"), model="shadow-alias", api_key="")
    calls = intercept(monkeypatch, metadata())
    await attest_local_model(cfg)
    assert calls == [("/api/show", {"model": cfg.model}, None)]


@pytest.mark.parametrize(
    ("value", "status"),
    [
        ({**metadata(), "remote_model": "forwarded"}, 200),
        ({**metadata("safetensors"), "remote_host": "https://remote.invalid"}, 200),
        ({"details": {"format": "gguf"}, "model_info": {}}, 200),
        ({}, 200),
        ({"error": "fixture"}, 404),
        (
            {
                **metadata(),
                "model_info": {"general.architecture": "x", "general.parameter_count": True},
            },
            200,
        ),
        (metadata("unknown"), 200),
        (metadata(["malformed"]), 200),
    ],
)
async def test_unknown_or_remote_model_receives_no_corpus(monkeypatch, value, status):
    cfg = replace(settings.provider_config("ollama"), model="ordinary-alias")
    calls = intercept(monkeypatch, value, status=status)
    with (
        pipeline_scope(local_only=True, routes={"document_title": cfg}),
        pytest.raises(ProcessingPolicyError),
    ):
        await llm.derive_title("PRIVATE-CORPUS")
    monkeypatch.setattr(settings, "embedding_model", cfg.model)
    with pipeline_scope(local_only=True), pytest.raises(ProcessingPolicyError):
        await embed_texts(["PRIVATE-CORPUS"])
    runtime = LocalRuntime(local_only=True)
    with pytest.raises(RuntimeFailure):
        await runtime.extract("PRIVATE-CORPUS", definitions()["commerce.order"])
    raw = await runtime.classify("PRIVATE-CORPUS", [definitions()["finance"]])
    assert raw["answers"] == {"finance": None}
    assert len(calls) == 4
    assert all(
        path == "/api/show" and set(payload) == {"model"} and "PRIVATE-CORPUS" not in str(payload)
        for path, payload, _ in calls
    )
