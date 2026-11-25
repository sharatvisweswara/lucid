"""Tests for durable chat conversations, tools, and service orchestration."""

import asyncio
import sys
import uuid as _uuid
from contextlib import suppress
from types import ModuleType
from unittest.mock import AsyncMock, patch

from hermione.db import async_session
from hermione.models.knowledge import (
    ChatConversation,
    ChatMessage,
    Document,
    DocumentStatus,
    Source,
    Summary,
)


async def _seed_source(name: str = "note") -> int:
    async with async_session() as session:
        existing = await session.execute(Source.__table__.select().where(Source.name == name))
        row = existing.first()
        if row:
            return row.id
        source = Source(name=name)
        session.add(source)
        await session.commit()
        await session.refresh(source)
        return source.id


async def _seed_document(title: str = "Doc", summary: str = "Summary text.") -> _uuid.UUID:
    source_id = await _seed_source()
    async with async_session() as session:
        document = Document(
            title=title,
            content_type="text/plain",
            normalized_content="Normalized document content.",
            source_id=source_id,
            status=DocumentStatus.ready,
            source_meta={"kind": "note"},
        )
        session.add(document)
        await session.flush()
        session.add(Summary(document_id=document.id, summary=summary, abstract=summary))
        await session.commit()
        return document.id


def test_chat_models_exist():
    assert ChatConversation.__tablename__ == "chat_conversations"
    assert ChatMessage.__tablename__ == "chat_messages"


def test_chat_prompt_disables_thinking_for_qwen(monkeypatch):
    from hermione.chat.agent import _build_run_prompt

    monkeypatch.setattr("hermione.chat.agent.settings.llm_ollama_model", "qwen3.5:4b")
    prompt = _build_run_prompt("", "Ping")

    assert prompt.startswith("/no_think\nUser message:\nPing\n")


def test_chat_stream_prompt_allows_thinking_for_qwen(monkeypatch):
    from hermione.chat.agent import _build_run_prompt

    monkeypatch.setattr("hermione.chat.agent.settings.llm_ollama_model", "qwen3.5:4b")
    prompt = _build_run_prompt("", "Ping", allow_thinking=True)

    assert prompt == "User message:\nPing\n"


def test_chat_prompt_prefers_chat_override_model(monkeypatch):
    from hermione.chat.agent import _build_run_prompt

    monkeypatch.setattr("hermione.chat.agent.settings.llm_ollama_model", "llama3.2:3b")
    monkeypatch.setattr("hermione.chat.agent.settings.chat_llm_model", "qwen3.5:4b")

    prompt = _build_run_prompt("", "Ping")

    assert prompt.startswith("/no_think\nUser message:\nPing\n")


def test_build_model_uses_chat_override_settings(monkeypatch):
    from hermione.chat.agent import _build_model

    agno_module = ModuleType("agno")
    agno_module.__path__ = []
    models_module = ModuleType("agno.models")
    models_module.__path__ = []
    openai_module = ModuleType("agno.models.openai")
    openai_module.__path__ = []
    like_module = ModuleType("agno.models.openai.like")
    captured: dict[str, object] = {}

    class FakeOpenAILike:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    like_module.OpenAILike = FakeOpenAILike
    openai_module.like = like_module
    models_module.openai = openai_module
    agno_module.models = models_module

    monkeypatch.setitem(sys.modules, "agno", agno_module)
    monkeypatch.setitem(sys.modules, "agno.models", models_module)
    monkeypatch.setitem(sys.modules, "agno.models.openai", openai_module)
    monkeypatch.setitem(sys.modules, "agno.models.openai.like", like_module)
    monkeypatch.setattr("hermione.chat.agent.settings.llm_provider", "ollama")
    monkeypatch.setattr(
        "hermione.chat.agent.settings.llm_ollama_base_url", "http://shared.local/v1"
    )
    monkeypatch.setattr("hermione.chat.agent.settings.llm_ollama_api_key", "shared-key")
    monkeypatch.setattr("hermione.chat.agent.settings.llm_ollama_model", "shared-model")
    monkeypatch.setattr("hermione.chat.agent.settings.chat_llm_base_url", "http://chat.local/v1")
    monkeypatch.setattr("hermione.chat.agent.settings.chat_llm_api_key", "chat-key")
    monkeypatch.setattr("hermione.chat.agent.settings.chat_llm_model", "chat-model")
    monkeypatch.setattr("hermione.chat.agent.settings.chat_llm_timeout", 42.0)

    model = _build_model()

    assert isinstance(model, FakeOpenAILike)
    assert captured == {
        "id": "chat-model",
        "api_key": "chat-key",
        "base_url": "http://chat.local/v1",
        "timeout": 42.0,
        "max_retries": 0,
    }


def test_chat_prompt_instructions_forbid_meta_reintroductions():
    from hermione.chat.prompts import INSTRUCTIONS

    assert any("direct continuation" in instruction for instruction in INSTRUCTIONS)
    assert any("Do not introduce yourself" in instruction for instruction in INSTRUCTIONS)
    assert any("Just accessed" in instruction for instruction in INSTRUCTIONS)
    assert any("follow-up" in instruction for instruction in INSTRUCTIONS)


async def test_create_conversation_persists_messages_and_citations():
    from hermione.chat.agent import ChatAgentResult
    from hermione.chat.service import create_conversation

    document_id = await _seed_document(title="RRF Notes", summary="Hybrid retrieval summary.")
    with patch("hermione.chat.service.run_chat_turn", new_callable=AsyncMock) as run_chat_turn:
        run_chat_turn.return_value = ChatAgentResult(
            content="Reciprocal Rank Fusion combines multiple rankings.",
            citation_document_ids=[str(document_id)],
            tool_trace=[
                {
                    "tool_name": "retrieve_context",
                    "arguments": {},
                    "returned_document_ids": [str(document_id)],
                }
            ],
        )
        conversation = await create_conversation("Explain RRF")

    assert conversation.title == "Explain RRF"
    assert conversation.status == "ready"
    assert len(conversation.messages) == 2
    assert conversation.messages[0].role == "user"
    assert conversation.messages[1].role == "assistant"
    assert conversation.messages[1].citations[0].document_id == document_id


async def test_send_message_appends_follow_up():
    from hermione.chat.agent import ChatAgentResult
    from hermione.chat.service import create_conversation, send_message

    first_doc = await _seed_document(title="First", summary="First summary.")
    second_doc = await _seed_document(title="Second", summary="Second summary.")
    with patch("hermione.chat.service.run_chat_turn", new_callable=AsyncMock) as run_chat_turn:
        run_chat_turn.side_effect = [
            ChatAgentResult(
                content="First answer.",
                citation_document_ids=[str(first_doc)],
                tool_trace=[],
            ),
            ChatAgentResult(
                content="Second answer with context.",
                citation_document_ids=[str(second_doc)],
                tool_trace=[],
            ),
        ]
        conversation = await create_conversation("First question")
        result = await send_message(conversation.id, "Second question")

    assert result.conversation.id == conversation.id
    assert len(result.conversation.messages) == 4
    assert result.user_message.role == "user"
    assert result.assistant_message.content == "Second answer with context."


async def test_send_message_failure_keeps_failed_assistant():
    from hermione.chat.service import create_conversation, send_message

    with patch("hermione.chat.service.run_chat_turn", new_callable=AsyncMock) as run_chat_turn:
        run_chat_turn.side_effect = [RuntimeError("model offline"), RuntimeError("model offline")]
        conversation = await create_conversation("First question")
        result = await send_message(conversation.id, "Second question")

    assert conversation.status == "failed"
    assert result.assistant_message.status == "failed"
    assert result.assistant_message.error == "Chat failed: model offline"
    assert result.assistant_message.content == "Chat failed: model offline"


async def test_stream_cancellation_persists_one_failed_assistant_message():
    """A disconnected stream leaves a retryable terminal message, not an orphaned user turn."""
    from hermione.chat.service import get_conversation, stream_message

    async def cancelled_stream_chat_turn(*, conversation_id, messages, allow_thinking):
        assert conversation_id
        assert allow_thinking is True
        raise asyncio.CancelledError()
        yield  # pragma: no cover - keeps this an async generator

    with patch("hermione.chat.service.stream_chat_turn", cancelled_stream_chat_turn):
        events = stream_message(None, "Disconnect safely")
        started = await anext(events)
        conversation_id = started.data["conversation"].id
        planning = await anext(events)
        assert planning.data == {"phase": "planning"}

        with suppress(asyncio.CancelledError):
            await anext(events)

    conversation = await get_conversation(conversation_id)
    assert conversation is not None
    assert [(message.role, message.status) for message in conversation.messages] == [
        ("user", "ready"),
        ("assistant", "failed"),
    ]
    assert conversation.messages[-1].content == "Chat failed: stream disconnected"


async def test_stream_closure_persists_one_failed_assistant_message():
    """Closing an SSE generator also leaves the committed user turn retryable."""
    from hermione.chat.service import get_conversation, stream_message

    events = stream_message(None, "Close safely")
    started = await anext(events)
    conversation_id = started.data["conversation"].id
    await events.aclose()

    conversation = await get_conversation(conversation_id)
    assert conversation is not None
    assert [(message.role, message.status) for message in conversation.messages] == [
        ("user", "ready"),
        ("assistant", "failed"),
    ]


async def test_send_message_surfaces_provider_error_text():
    from hermione.chat.service import create_conversation

    with patch("hermione.chat.service.run_chat_turn", new_callable=AsyncMock) as run_chat_turn:
        run_chat_turn.side_effect = RuntimeError(
            "registry.ollama.ai/library/gemma3:4b does not support tools"
        )
        conversation = await create_conversation("Why did this fail?")

    assert conversation.messages[-1].status == "failed"
    assert (
        conversation.messages[-1].content
        == "Chat failed: registry.ollama.ai/library/gemma3:4b does not support tools"
    )


async def test_retry_message_updates_failed_assistant_in_place():
    from hermione.chat.agent import ChatAgentResult
    from hermione.chat.service import create_conversation, retry_message

    document_id = await _seed_document(title="Retry doc", summary="Retry summary.")
    with patch("hermione.chat.service.run_chat_turn", new_callable=AsyncMock) as run_chat_turn:
        run_chat_turn.side_effect = [
            RuntimeError("temporary outage"),
            ChatAgentResult(
                content="Recovered answer.",
                citation_document_ids=[str(document_id)],
                tool_trace=[],
            ),
        ]
        conversation = await create_conversation("Need retry")
        failed = conversation.messages[-1]
        retried = await retry_message(conversation.id, failed.id)

    assert retried.assistant_message.id == failed.id
    assert retried.assistant_message.status == "ready"
    assert retried.assistant_message.content == "Recovered answer."


async def test_retry_message_surfaces_new_failure_text():
    from hermione.chat.service import create_conversation, retry_message

    with patch("hermione.chat.service.run_chat_turn", new_callable=AsyncMock) as run_chat_turn:
        run_chat_turn.side_effect = [
            RuntimeError("first failure"),
            RuntimeError("second failure"),
        ]
        conversation = await create_conversation("Need retry")
        failed = conversation.messages[-1]
        retried = await retry_message(conversation.id, failed.id)

    assert retried.assistant_message.id == failed.id
    assert retried.assistant_message.status == "failed"
    assert retried.assistant_message.content == "Chat failed: second failure"


async def test_list_recent_conversations_returns_latest_first():
    from hermione.chat.agent import ChatAgentResult
    from hermione.chat.service import create_conversation, list_recent_conversations

    with patch("hermione.chat.service.run_chat_turn", new_callable=AsyncMock) as run_chat_turn:
        run_chat_turn.return_value = ChatAgentResult(
            content="Answer.",
            citation_document_ids=[],
            tool_trace=[],
        )
        await create_conversation("First")
        await create_conversation("Second")

    rows = await list_recent_conversations()
    assert rows[0].title == "Second"
    assert rows[1].title == "First"


async def test_chat_tools_handle_invalid_document_id():
    from hermione.chat.tools import ToolEvidenceCollector, build_tools

    collector = ToolEvidenceCollector()
    _retrieve_context, _search_documents, open_document, _related_documents, _confirmed = (
        build_tools(collector)
    )

    result = await open_document("not-a-uuid")

    assert result["ok"] is False
    assert collector.tool_trace[0]["tool_name"] == "open_document"


async def test_chat_tools_normalize_null_limits_to_defaults():
    """Tool-capable models may send explicit null for optional limit fields."""
    from hermione.chat.tools import ToolEvidenceCollector, build_tools

    collector = ToolEvidenceCollector()
    retrieve_context, search_documents, _open_document, _related_documents, _confirmed = (
        build_tools(collector)
    )

    with (
        patch("hermione.chat.tools.search_chunks", new_callable=AsyncMock) as search_chunks,
        patch("hermione.chat.tools.search", new_callable=AsyncMock) as search,
    ):
        search_chunks.return_value = []
        search.return_value = []

        await retrieve_context("constellation", limit=None)
        await search_documents("constellation", limit=None)

    search_chunks.assert_awaited_once_with("constellation", limit=8)
    search.assert_awaited_once_with("constellation", limit=5, expand=True)
    assert [trace["arguments"]["limit"] for trace in collector.tool_trace] == [8, 5]
