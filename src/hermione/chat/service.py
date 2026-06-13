"""Conversation persistence and agent orchestration for Hermione chat."""

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from hermione.chat.agent import ChatAgentMessage, run_chat_turn
from hermione.db import async_session
from hermione.models.knowledge import ChatConversation, ChatMessage, Document

_TITLE_LIMIT = 80

log = logging.getLogger(__name__)


class ChatConversationNotFound(Exception):
    pass


class ChatMessageNotFound(Exception):
    pass


class ChatMessageNotRetryable(Exception):
    pass


@dataclass
class StoredCitation:
    document_id: uuid.UUID
    title: str
    summary: str


@dataclass
class StoredChatMessage:
    id: uuid.UUID
    role: str
    content: str
    status: str
    citations: list[StoredCitation] = field(default_factory=list)
    tool_trace: list[dict] | None = None
    error: str | None = None
    created_at: datetime | None = None


@dataclass
class StoredConversation:
    id: uuid.UUID
    title: str
    preview: str
    status: str
    created_at: datetime
    updated_at: datetime
    messages: list[StoredChatMessage] = field(default_factory=list)


@dataclass
class SendMessageResult:
    user_message: StoredChatMessage
    assistant_message: StoredChatMessage
    conversation: StoredConversation


@dataclass
class RecentConversation:
    id: uuid.UUID
    title: str
    preview: str
    status: str
    updated_at: datetime


def _public_error_message(exc: Exception) -> str:
    message = " ".join(str(exc).split()).strip()
    if not message:
        return "Chat failed for an unknown reason."
    return f"Chat failed: {message}"


def _clean_message(content: str) -> str:
    cleaned = content.strip()
    if not cleaned:
        raise ValueError("message must not be empty")
    return cleaned


def _derive_title(content: str) -> str:
    title = " ".join(content.split())
    if len(title) <= _TITLE_LIMIT:
        return title
    return title[: _TITLE_LIMIT - 1].rstrip() + "…"


def _preview_from_text(content: str) -> str:
    stripped = content.strip()
    if not stripped:
        return ""
    for sep in (". ", ".\n"):
        idx = stripped.find(sep)
        if idx > 0:
            candidate = stripped[: idx + 1].strip()
            if candidate:
                return candidate
    return stripped[:160].strip()


def _hydrate_message(row: ChatMessage) -> StoredChatMessage:
    return StoredChatMessage(
        id=row.id,
        role=row.role,
        content=row.content,
        status=row.status,
        citations=[
            StoredCitation(
                document_id=uuid.UUID(citation["document_id"]),
                title=citation["title"],
                summary=citation["summary"],
            )
            for citation in (row.citations or [])
        ],
        tool_trace=row.tool_trace,
        error=row.error,
        created_at=row.created_at,
    )


def _hydrate_conversation(row: ChatConversation) -> StoredConversation:
    return StoredConversation(
        id=row.id,
        title=row.title,
        preview=row.preview,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
        messages=[_hydrate_message(message) for message in row.messages],
    )


async def _load_citations(document_ids: list[str]) -> list[dict]:
    ordered_ids: list[uuid.UUID] = []
    seen: set[uuid.UUID] = set()
    for raw_id in document_ids:
        parsed = uuid.UUID(raw_id)
        if parsed not in seen:
            seen.add(parsed)
            ordered_ids.append(parsed)

    if not ordered_ids:
        return []

    async with async_session() as session:
        result = await session.execute(
            select(Document)
            .options(joinedload(Document.summary))
            .where(Document.id.in_(ordered_ids))
        )
        docs = {doc.id: doc for doc in result.scalars().all()}

    citations: list[dict] = []
    for document_id in ordered_ids:
        doc = docs.get(document_id)
        if doc is None:
            continue
        summary = ""
        if doc.summary:
            summary = doc.summary.summary or doc.summary.abstract or ""
        citations.append(
            {
                "document_id": str(doc.id),
                "title": doc.title,
                "summary": summary,
            }
        )
    return citations


async def _load_conversation(conversation_id: uuid.UUID) -> ChatConversation | None:
    async with async_session() as session:
        return await _load_conversation_in_session(session, conversation_id)


async def _load_conversation_in_session(
    session,
    conversation_id: uuid.UUID,
) -> ChatConversation | None:
    stmt = (
        select(ChatConversation)
        .options(joinedload(ChatConversation.messages))
        .where(ChatConversation.id == conversation_id)
    )
    return (await session.execute(stmt)).unique().scalar_one_or_none()


async def _next_message_position(session, conversation_id: uuid.UUID) -> int:
    result = await session.execute(
        select(func.coalesce(func.max(ChatMessage.position) + 1, 0)).where(
            ChatMessage.conversation_id == conversation_id
        )
    )
    return int(result.scalar_one())


async def get_conversation(conversation_id: uuid.UUID) -> StoredConversation | None:
    row = await _load_conversation(conversation_id)
    if row is None:
        return None
    return _hydrate_conversation(row)


async def list_recent_conversations(limit: int = 20) -> list[RecentConversation]:
    async with async_session() as session:
        result = await session.execute(
            select(ChatConversation)
            .order_by(ChatConversation.updated_at.desc())
            .limit(limit)
        )
        rows = result.scalars().all()
        return [
            RecentConversation(
                id=row.id,
                title=row.title,
                preview=row.preview,
                status=row.status,
                updated_at=row.updated_at,
            )
            for row in rows
        ]


async def create_conversation(message: str) -> StoredConversation:
    return (await send_message(None, message)).conversation


async def send_message(
    conversation_id: uuid.UUID | None,
    content: str,
) -> SendMessageResult:
    cleaned = _clean_message(content)

    async with async_session() as session:
        conversation: ChatConversation | None = None
        if conversation_id is not None:
            conversation = await _load_conversation_in_session(session, conversation_id)
            if conversation is None:
                raise ChatConversationNotFound(str(conversation_id))
        else:
            conversation = ChatConversation(
                title=_derive_title(cleaned),
                preview="",
                status="ready",
            )
            session.add(conversation)
            await session.flush()

        next_position = await _next_message_position(session, conversation.id)
        user_row = ChatMessage(
            conversation_id=conversation.id,
            position=next_position,
            role="user",
            content=cleaned,
            status="ready",
        )
        session.add(user_row)
        await session.commit()
        await session.refresh(user_row)

    stored = await _load_conversation(conversation.id)
    assert stored is not None
    transcript = [
        ChatAgentMessage(role=message.role, content=message.content) for message in stored.messages
    ]

    assistant_status = "ready"
    assistant_content = ""
    assistant_error = None
    tool_trace = None
    citation_rows: list[dict] | None = None
    try:
        agent_result = await run_chat_turn(
            conversation_id=str(stored.id),
            messages=transcript,
        )
        assistant_content = agent_result.content
        citation_rows = await _load_citations(agent_result.citation_document_ids)
        tool_trace = agent_result.tool_trace
    except Exception as exc:
        assistant_status = "failed"
        assistant_error = _public_error_message(exc)
        assistant_content = assistant_error
        log.exception("chat conversation %s turn failed", stored.id)

    async with async_session() as session:
        conversation = await _load_conversation_in_session(session, stored.id)
        assert conversation is not None
        assistant_row = ChatMessage(
            conversation_id=conversation.id,
            position=await _next_message_position(session, conversation.id),
            role="assistant",
            content=assistant_content,
            status=assistant_status,
            citations=citation_rows,
            tool_trace=tool_trace,
            error=assistant_error,
        )
        session.add(assistant_row)
        conversation.preview = _preview_from_text(assistant_content)
        conversation.status = assistant_status
        conversation.updated_at = func.now()
        await session.commit()
        await session.refresh(assistant_row)

    conversation = await get_conversation(stored.id)
    assert conversation is not None
    return SendMessageResult(
        user_message=_hydrate_message(user_row),
        assistant_message=_hydrate_message(assistant_row),
        conversation=conversation,
    )


async def retry_message(conversation_id: uuid.UUID, message_id: uuid.UUID) -> SendMessageResult:
    async with async_session() as session:
        conversation = await _load_conversation_in_session(session, conversation_id)
        if conversation is None:
            raise ChatConversationNotFound(str(conversation_id))

        target = next(
            (message for message in conversation.messages if message.id == message_id),
            None,
        )
        if target is None:
            raise ChatMessageNotFound(str(message_id))
        if target.role != "assistant" or target.status != "failed":
            raise ChatMessageNotRetryable(str(message_id))
        if target.position == 0:
            raise ChatMessageNotRetryable(str(message_id))

        previous = conversation.messages[target.position - 1]
        if previous.role != "user":
            raise ChatMessageNotRetryable(str(message_id))

        transcript = [
            ChatAgentMessage(role=message.role, content=message.content)
            for message in conversation.messages[: target.position]
        ]

    assistant_status = "ready"
    assistant_content = ""
    assistant_error = None
    tool_trace = None
    citation_rows: list[dict] | None = None
    try:
        agent_result = await run_chat_turn(
            conversation_id=str(conversation_id),
            messages=transcript,
        )
        assistant_content = agent_result.content
        citation_rows = await _load_citations(agent_result.citation_document_ids)
        tool_trace = agent_result.tool_trace
    except Exception as exc:
        assistant_status = "failed"
        assistant_error = _public_error_message(exc)
        assistant_content = assistant_error
        log.exception(
            "chat conversation %s retry failed for message %s",
            conversation_id,
            message_id,
        )

    async with async_session() as session:
        conversation = await _load_conversation_in_session(session, conversation_id)
        assert conversation is not None
        target = next(message for message in conversation.messages if message.id == message_id)
        target.content = assistant_content
        target.status = assistant_status
        target.citations = citation_rows
        target.tool_trace = tool_trace
        target.error = assistant_error
        conversation.preview = _preview_from_text(assistant_content)
        conversation.status = assistant_status
        conversation.updated_at = func.now()
        await session.commit()
        await session.refresh(target)

        previous = next(
            message
            for message in conversation.messages
            if message.position == target.position - 1
        )

    refreshed = await get_conversation(conversation_id)
    assert refreshed is not None
    return SendMessageResult(
        user_message=_hydrate_message(previous),
        assistant_message=_hydrate_message(target),
        conversation=refreshed,
    )
