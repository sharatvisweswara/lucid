"""Opt-in end-to-end coverage for streaming chat against a local Ollama tool model."""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import pytest
from httpx import ASGITransport, AsyncClient

from hermione.api.app import app
from hermione.config import settings
from hermione.db import async_session
from hermione.embed import embed_query
from hermione.models.knowledge import Chunk, Document, DocumentStatus, Source, Summary

_OPT_IN_ENV = "HERMIONE_OLLAMA_E2E"
_QUESTION = (
    "Use Hermione's retrieve_context tool before answering this corpus question: "
    "What is the Hermione streaming smoke-test constellation codeword?"
)
_CORPUS_TEXT = (
    "The Hermione streaming smoke-test constellation codeword is STREAM-417. "
    "This sentence is seeded only for the real Ollama streaming chat smoke test."
)


def _ollama_root(base_url: str) -> str:
    root = base_url.rstrip("/")
    return root.removesuffix("/v1")


def _get_json(url: str, *, payload: dict | None = None) -> dict:
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"} if body else {},
        method="POST" if body else "GET",
    )
    with urlopen(request, timeout=2) as response:  # noqa: S310 - loopback-only opt-in probe
        return json.load(response)


def _model_entry(models: Iterable[dict], requested: str) -> dict | None:
    requested_base = requested.removesuffix(":latest")
    for model in models:
        name = str(model.get("name") or model.get("model") or "")
        if name == requested or name.removesuffix(":latest") == requested_base:
            return model
    return None


def _ollama_skip_reason() -> str | None:
    if os.environ.get(_OPT_IN_ENV, "").lower() not in {"1", "true", "yes"}:
        return f"set {_OPT_IN_ENV}=1 to run the local Ollama streaming smoke test"

    provider = settings.chat_llm_provider_config
    if provider.name != "ollama":
        return "chat provider is not Ollama; set LLM_PROVIDER=ollama for this smoke test"

    try:
        models = _get_json(f"{_ollama_root(provider.base_url)}/api/tags").get("models", [])
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return f"configured Ollama is unavailable at {provider.base_url}: {exc}"

    chat_model = _model_entry(models, provider.model)
    if chat_model is None:
        return f"configured Ollama chat model is unavailable: {provider.model}"
    if "tools" not in set(chat_model.get("capabilities", [])):
        return f"configured Ollama model does not advertise tool calling: {provider.model}"

    try:
        embedding_models = _get_json(
            f"{_ollama_root(settings.embedding_base_url)}/api/tags"
        ).get("models", [])
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return f"configured Ollama embedding endpoint is unavailable: {exc}"
    if _model_entry(embedding_models, settings.embedding_model) is None:
        return f"configured Ollama embedding model is unavailable: {settings.embedding_model}"
    return None


_SKIP_REASON = _ollama_skip_reason()
if _SKIP_REASON:
    pytest.skip(_SKIP_REASON, allow_module_level=True)


async def _seed_corpus_document() -> Document:
    embedding = await embed_query(_QUESTION)
    async with async_session() as session:
        source = Source(name="ollama-stream-smoke")
        session.add(source)
        await session.flush()
        document = Document(
            title="Hermione Ollama streaming smoke corpus",
            content_type="text/plain",
            normalized_content=_CORPUS_TEXT,
            source_id=source.id,
            status=DocumentStatus.ready,
            source_meta={"test": "ollama-stream-chat-e2e"},
        )
        session.add(document)
        await session.flush()
        session.add(Summary(document_id=document.id, summary=_CORPUS_TEXT, abstract=_CORPUS_TEXT))
        session.add(
            Chunk(
                document_id=document.id,
                position=0,
                content=_CORPUS_TEXT,
                embedding=embedding,
                section_path="Smoke test",
                chunk_type="paragraph",
            )
        )
        await session.commit()
        return document


async def _read_sse_events(response) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    event_name: str | None = None
    data_lines: list[str] = []
    async for line in response.aiter_lines():
        if not line:
            if event_name is not None:
                events.append((event_name, json.loads("\n".join(data_lines))))
            event_name, data_lines = None, []
        elif line.startswith("event:"):
            event_name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_lines.append(line.split(":", 1)[1].strip())
    if event_name is not None:
        events.append((event_name, json.loads("\n".join(data_lines))))
    return events


async def test_ollama_streaming_chat_emits_progress_and_persists_citation():
    """A real streamed turn must emit lifecycle events and persist tool evidence."""
    document = await _seed_corpus_document()
    async with (
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
        client.stream(
            "POST",
            "/api/intelligence/chat/conversations/stream",
            json={"message": _QUESTION},
        ) as response,
    ):
        events = await _read_sse_events(response)

    assert response.status_code == 200
    names = [name for name, _ in events]
    assert names[0] == "message_started"
    assert names[-1] == "message_completed"
    assert "tool_call_started" in names
    assert "tool_call_completed" in names
    assert "assistant_delta" in names
    assert {"planning", "calling_tool", "finalizing"}.issubset(
        data["phase"] for name, data in events if name == "phase"
    )

    assistant = events[-1][1]["assistant_message"]
    assert assistant["status"] == "ready", assistant
    assert any(citation["document_id"] == str(document.id) for citation in assistant["citations"])
