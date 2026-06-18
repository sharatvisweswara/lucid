"""Tests for durable chat conversations, tools, and service orchestration."""

import uuid as _uuid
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
    _retrieve_context, _search_documents, open_document, _related_documents = build_tools(
        collector
    )

    result = await open_document("not-a-uuid")

    assert result["ok"] is False
    assert collector.tool_trace[0]["tool_name"] == "open_document"
