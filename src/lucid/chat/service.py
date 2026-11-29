"""Conversation persistence and agent orchestration for Lucid chat."""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from lucid.chat.agent import ChatAgentMessage, run_chat_turn, stream_chat_turn
from lucid.db import async_session
from lucid.models.knowledge import ChatConversation, ChatMessage, Document, ScheduledAIRun
from lucid.schedules.execution import bound_run, conversation_access
from lucid.schedules.profiles import ScheduleExecutionError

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
    # Optional chunk anchor; chat citations currently leave these null and the
    # web UI falls back to a top-of-article highlight.
    chunk_id: int | None = None
    section_path: str | None = None
    page: int | None = None
    order: int | None = None
    text: str | None = None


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
    profile_id: str | None = None
    model_label: str | None = None


@dataclass
class SendMessageResult:
    user_message: StoredChatMessage
    assistant_message: StoredChatMessage
    conversation: StoredConversation


@dataclass
class StreamMessageEvent:
    event: str
    data: dict[str, Any]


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


def _agent_message(row: ChatMessage) -> ChatAgentMessage:
    """Retain source restrictions when a stored conversation changes model providers."""
    # Scheduled answers number citations in display order. Keep that order on replay.
    ids = [str(item["document_id"]) for item in row.citations or [] if item.get("document_id")]
    displayed = tuple(ids)
    generations = {}
    for trace in row.tool_trace or []:
        participants = list(trace.get("returned_document_ids", []))
        origin = trace.get("arguments", {}).get("document_id")
        if origin and trace.get("tool_name") in {"related_documents", "confirmed_connections"}:
            participants.append(origin)
        for item in participants:
            key = str(item)
            ids.append(key)
            version = trace.get("evidence_generations", {}).get(key)
            if key in generations and generations[key] != version:
                generations[key] = None
            else:
                generations[key] = version
    return ChatAgentMessage(
        role=row.role,
        content=row.content,
        source_document_ids=tuple(dict.fromkeys(ids)),
        evidence_generations=generations,
        displayed_citation_ids=displayed,
    )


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
                chunk_id=citation.get("chunk_id"),
                section_path=citation.get("section_path"),
                page=citation.get("page"),
                order=citation.get("order"),
                text=citation.get("text"),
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
        profile_id=(row.model_profile or {}).get("id"),
        model_label=(row.model_profile or {}).get("label"),
    )


@dataclass
class PreparedTurn:
    conversation: StoredConversation
    user_message: StoredChatMessage
    transcript: list[ChatAgentMessage]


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
    async with async_session() as session:
        run = await bound_run(session, conversation_id)
        await conversation_access(session, run)
        row = await _load_conversation_in_session(session, conversation_id)
        if row is None:
            return None
        if run is not None and run.opened_at is None:
            run.opened_at = datetime.now(UTC)
            await session.commit()
    return _hydrate_conversation(row)


async def list_recent_conversations(limit: int = 20) -> list[RecentConversation]:
    async with async_session() as session:
        result = await session.execute(
            select(ChatConversation, ScheduledAIRun)
            .outerjoin(ScheduledAIRun, ScheduledAIRun.conversation_id == ChatConversation.id)
            .where(
                (ScheduledAIRun.id.is_(None))
                | (
                    (ScheduledAIRun.status == "succeeded")
                    & (
                        (ScheduledAIRun.opened_at.is_not(None))
                        | (ScheduledAIRun.coverage["reviewed_count"].as_integer() > 0)
                    )
                )
            )
            .order_by(ChatConversation.updated_at.desc())
            .limit(limit)
        )
        rows = []
        for row, run in result:
            try:
                await conversation_access(session, run)
            except ScheduleExecutionError:
                continue
            rows.append(row)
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


async def _prepare_turn(
    conversation_id: uuid.UUID | None,
    content: str,
    profile_id: str | None = None,
) -> PreparedTurn:
    from lucid.model_routing import new_general_profile, operator_default, pinned, resolve_step

    cleaned = _clean_message(content)

    async with async_session() as session:
        conversation: ChatConversation | None = None
        if conversation_id is not None:
            conversation = await _load_conversation_in_session(session, conversation_id)
            if conversation is None:
                raise ChatConversationNotFound(str(conversation_id))
            if not conversation.model_profile:
                conversation.model_profile = pinned(operator_default("chat"))
            if await bound_run(session, conversation_id):
                raise ScheduleExecutionError("use_scheduled_conversation_turns")
        else:
            conversation = ChatConversation(
                title=_derive_title(cleaned),
                model_profile=await new_general_profile(profile_id)
                if profile_id
                else pinned(await resolve_step("chat", session=session)),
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
        conversation.status = "processing"
        conversation.updated_at = func.now()
        await session.commit()
        await session.refresh(user_row)

    stored = await _load_conversation(conversation.id)
    assert stored is not None
    transcript = [_agent_message(message) for message in stored.messages]
    return PreparedTurn(
        conversation=stored,
        user_message=_hydrate_message(user_row),
        transcript=transcript,
    )


async def _insert_assistant_message(
    conversation_id: uuid.UUID,
    *,
    assistant_content: str,
    assistant_status: str,
    assistant_error: str | None,
    tool_trace: list[dict] | None,
    citation_rows: list[dict] | None,
) -> tuple[StoredChatMessage, StoredConversation]:
    async with async_session() as session:
        conversation = await _load_conversation_in_session(session, conversation_id)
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

    stored = await get_conversation(conversation_id)
    assert stored is not None
    return _hydrate_message(assistant_row), stored


async def create_conversation(message: str, profile_id: str | None = None) -> StoredConversation:
    return (await send_message(None, message, profile_id=profile_id)).conversation


async def send_message(
    conversation_id: uuid.UUID | None,
    content: str,
    profile_id: str | None = None,
) -> SendMessageResult:
    prepared = await _prepare_turn(conversation_id, content, profile_id)

    assistant_status = "ready"
    assistant_content = ""
    assistant_error = None
    tool_trace = None
    citation_rows: list[dict] | None = None
    try:
        agent_result = await run_chat_turn(
            conversation_id=str(prepared.conversation.id),
            messages=prepared.transcript,
        )
        assistant_content = agent_result.content
        citation_rows = await _load_citations(agent_result.citation_document_ids)
        tool_trace = agent_result.tool_trace
    except Exception as exc:
        assistant_status = "failed"
        assistant_error = _public_error_message(exc)
        assistant_content = assistant_error
        log.exception("chat conversation %s turn failed", prepared.conversation.id)

    assistant_message, conversation = await _insert_assistant_message(
        prepared.conversation.id,
        assistant_content=assistant_content,
        assistant_status=assistant_status,
        assistant_error=assistant_error,
        tool_trace=tool_trace,
        citation_rows=citation_rows,
    )
    return SendMessageResult(
        user_message=prepared.user_message,
        assistant_message=assistant_message,
        conversation=conversation,
    )


async def stream_message(
    conversation_id: uuid.UUID | None,
    content: str,
    profile_id: str | None = None,
) -> AsyncIterator[StreamMessageEvent]:
    prepared = await _prepare_turn(conversation_id, content, profile_id)
    assistant_status = "ready"
    assistant_content = ""
    assistant_error = None
    tool_trace = None
    citation_rows: list[dict] | None = None
    assistant_message: StoredChatMessage | None = None
    conversation: StoredConversation | None = None
    finalization_task = None

    try:
        yield StreamMessageEvent(
            event="message_started",
            data={
                "conversation": prepared.conversation,
                "user_message": prepared.user_message,
            },
        )
        yield StreamMessageEvent(event="phase", data={"phase": "planning"})

        try:
            async for update in stream_chat_turn(
                conversation_id=str(prepared.conversation.id),
                messages=prepared.transcript,
                allow_thinking=True,
            ):
                if update.kind == "thinking_started":
                    # Keep provider reasoning private; the planning phase is
                    # the deliberately compact user-facing progress signal.
                    continue
                elif update.kind == "thinking_delta":
                    continue
                elif update.kind == "tool_call_started":
                    yield StreamMessageEvent(event="phase", data={"phase": "calling_tool"})
                    yield StreamMessageEvent(
                        event="tool_call_started",
                        data={
                            "tool_name": update.tool_name,
                            "arguments": update.tool_args,
                        },
                    )
                elif update.kind == "tool_call_completed":
                    yield StreamMessageEvent(
                        event="tool_call_completed",
                        data={
                            "tool_name": update.tool_name,
                            "arguments": update.tool_args,
                            "returned_document_ids": update.returned_document_ids or [],
                        },
                    )
                elif update.kind == "tool_call_failed":
                    yield StreamMessageEvent(
                        event="tool_call_failed",
                        data={
                            "tool_name": update.tool_name,
                            "arguments": update.tool_args,
                        },
                    )
                elif update.kind == "assistant_delta":
                    assistant_content += update.content or ""
                    yield StreamMessageEvent(
                        event="assistant_delta",
                        data={"content": update.content or ""},
                    )
                elif update.kind == "completed":
                    assert update.result is not None
                    assistant_content = update.result.content
                    citation_rows = await _load_citations(update.result.citation_document_ids)
                    tool_trace = update.result.tool_trace
        except Exception as exc:
            assistant_status = "failed"
            assistant_error = _public_error_message(exc)
            assistant_content = assistant_error
            log.exception("chat conversation %s stream failed", prepared.conversation.id)

        # Shield the write so an ASGI cancellation cannot interrupt a database
        # commit and then cause the cancellation handler to append a duplicate.
        finalization_task = asyncio.create_task(
            _insert_assistant_message(
                prepared.conversation.id,
                assistant_content=assistant_content,
                assistant_status=assistant_status,
                assistant_error=assistant_error,
                tool_trace=tool_trace,
                citation_rows=citation_rows,
            )
        )
        assistant_message, conversation = await asyncio.shield(finalization_task)
        yield StreamMessageEvent(event="phase", data={"phase": "finalizing"})
        terminal_event = "message_completed" if assistant_status == "ready" else "message_failed"
        yield StreamMessageEvent(
            event=terminal_event,
            data={
                "conversation": conversation,
                "user_message": prepared.user_message,
                "assistant_message": assistant_message,
            },
        )
    except (asyncio.CancelledError, GeneratorExit):
        # The user turn is committed before this generator begins. Make every
        # cancellation terminal and retryable, including cancellation while a
        # successful finalization write is in flight.
        log.info("chat conversation %s stream disconnected", prepared.conversation.id)
        if finalization_task is not None:
            await asyncio.shield(finalization_task)
        elif assistant_message is None:
            assistant_error = "Chat failed: stream disconnected"
            await asyncio.shield(
                _insert_assistant_message(
                    prepared.conversation.id,
                    assistant_content=assistant_error,
                    assistant_status="failed",
                    assistant_error=assistant_error,
                    tool_trace=tool_trace,
                    citation_rows=citation_rows,
                )
            )
        raise


async def retry_message(conversation_id: uuid.UUID, message_id: uuid.UUID) -> SendMessageResult:
    async with async_session() as session:
        conversation = await _load_conversation_in_session(session, conversation_id)
        if await bound_run(session, conversation_id):
            raise ScheduleExecutionError("use_scheduled_conversation_turns")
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
            _agent_message(message) for message in conversation.messages[: target.position]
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
            message for message in conversation.messages if message.position == target.position - 1
        )

    refreshed = await get_conversation(conversation_id)
    assert refreshed is not None
    return SendMessageResult(
        user_message=_hydrate_message(previous),
        assistant_message=_hydrate_message(target),
        conversation=refreshed,
    )
