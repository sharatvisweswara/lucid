"""Opt-in end-to-end coverage for chat against a local Ollama tool model."""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import pytest

from hermione.config import settings
from hermione.db import async_session
from hermione.embed import embed_query
from hermione.models.knowledge import Chunk, Document, DocumentStatus, Source, Summary

_OPT_IN_ENV = "HERMIONE_OLLAMA_E2E"
_RETRIEVAL_TOOLS = {"retrieve_context", "search_documents"}
_QUESTION = (
    "Use Hermione's retrieve_context tool before answering this corpus question: "
    "What is the Hermione smoke-test constellation codeword?"
)
_CORPUS_TEXT = (
    "The Hermione smoke-test constellation codeword is ORBIT-417. "
    "This sentence is seeded only for the real Ollama chat smoke test."
)


def _ollama_root(base_url: str) -> str:
    root = base_url.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    return root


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
        return f"set {_OPT_IN_ENV}=1 to run the local Ollama smoke test"

    provider = settings.chat_llm_provider_config
    if provider.name != "ollama":
        return "chat provider is not Ollama; set LLM_PROVIDER=ollama for this smoke test"

    try:
        payload = _get_json(f"{_ollama_root(provider.base_url)}/api/tags")
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return f"configured Ollama is unavailable at {provider.base_url}: {exc}"

    models = payload.get("models", [])
    chat_model = _model_entry(models, provider.model)
    if chat_model is None:
        return f"configured Ollama chat model is unavailable: {provider.model}"

    capabilities = set(chat_model.get("capabilities", []))
    if "tools" not in capabilities:
        try:
            details = _get_json(
                f"{_ollama_root(provider.base_url)}/api/show",
                payload={"name": provider.model},
            )
        except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            return f"could not inspect tool support for Ollama model {provider.model}: {exc}"
        capabilities = set(details.get("capabilities", []))
    if "tools" not in capabilities:
        return f"configured Ollama model does not advertise tool calling: {provider.model}"

    embedding_root = _ollama_root(settings.embedding_base_url)
    try:
        embedding_payload = _get_json(f"{embedding_root}/api/tags")
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return f"configured Ollama embedding endpoint is unavailable: {exc}"
    if _model_entry(embedding_payload.get("models", []), settings.embedding_model) is None:
        return f"configured Ollama embedding model is unavailable: {settings.embedding_model}"

    return None


_SKIP_REASON = _ollama_skip_reason()
if _SKIP_REASON:
    pytest.skip(_SKIP_REASON, allow_module_level=True)


async def _seed_corpus_document() -> Document:
    embedding = await embed_query(_QUESTION)
    async with async_session() as session:
        source = Source(name="ollama-smoke")
        session.add(source)
        await session.flush()

        document = Document(
            title="Hermione Ollama smoke corpus",
            content_type="text/plain",
            normalized_content=_CORPUS_TEXT,
            source_id=source.id,
            status=DocumentStatus.ready,
            source_meta={"test": "ollama-chat-e2e"},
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


async def test_ollama_chat_retrieves_and_persists_citations():
    """A real Ollama turn must call retrieval and persist its evidence citation."""
    from hermione.chat.service import create_conversation, get_conversation

    document = await _seed_corpus_document()
    conversation = await create_conversation(_QUESTION)

    assistant = conversation.messages[-1]
    assert assistant.role == "assistant"
    assert assistant.status == "ready", assistant.content

    retrieval_calls = [
        trace
        for trace in (assistant.tool_trace or [])
        if trace.get("tool_name") in _RETRIEVAL_TOOLS
    ]
    assert retrieval_calls, assistant.tool_trace
    assert str(document.id) in retrieval_calls[0]["returned_document_ids"]
    assert any(citation.document_id == document.id for citation in assistant.citations)

    persisted = await get_conversation(conversation.id)
    assert persisted is not None
    persisted_assistant = persisted.messages[-1]
    assert persisted_assistant.status == "ready"
    assert persisted_assistant.citations[0].document_id == document.id
    assert persisted_assistant.citations[0].title == document.title
