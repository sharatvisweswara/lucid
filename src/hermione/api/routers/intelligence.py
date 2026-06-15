"""Intelligence endpoints — async ask/search sessions and durable chat."""

import json
import uuid

from fastapi import APIRouter, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse

from hermione.api.errors import APIError
from hermione.api.schemas import (
    ChatConversationMessageModel,
    ChatConversationModel,
    ChatMessageResponseModel,
    ChatRequest,
    ChatResponseModel,
    Citation,
    CreateChatConversationRequest,
    CreateSessionRequest,
    IntelligenceSessionModel,
    RecentIntelligenceItemModel,
    SendChatMessageRequest,
    SendChatMessageResponseModel,
)
from hermione.chat.service import (
    ChatConversationNotFound,
    ChatMessageNotFound,
    ChatMessageNotRetryable,
    create_conversation,
    get_conversation,
    list_recent_conversations,
    retry_message,
    send_message,
    stream_message,
)
from hermione.intelligence.service import (
    create_session,
    get_session,
    list_recent,
    redo_session,
)
from hermione.workers.intelligence import run_intelligence_session

router = APIRouter()

_VALID_MODES = {"ask", "search"}


def _to_model(s) -> IntelligenceSessionModel:
    """Map an ORM session row to its API model."""
    return IntelligenceSessionModel(
        id=s.id,
        mode=s.mode,
        query=s.query,
        preview=s.preview,
        status=s.status,
        result=s.result,
        error=s.error,
        updated_at=s.updated_at,
    )


def _to_citation_model(citation) -> Citation:
    if isinstance(citation, dict):
        return Citation(
            document_id=citation["document_id"],
            title=citation["title"],
            summary=citation["summary"],
        )
    return Citation(
        document_id=citation.document_id,
        title=citation.title,
        summary=citation.summary,
    )


def _to_chat_message_model(message) -> ChatConversationMessageModel:
    return ChatConversationMessageModel(
        id=message.id,
        role=message.role,
        content=message.content,
        status=message.status,
        citations=[_to_citation_model(citation) for citation in (message.citations or [])],
        tool_trace=message.tool_trace,
        error=message.error,
        created_at=message.created_at,
    )


def _to_chat_conversation_model(conversation) -> ChatConversationModel:
    return ChatConversationModel(
        id=conversation.id,
        title=conversation.title,
        preview=conversation.preview,
        status=conversation.status,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=[_to_chat_message_model(message) for message in conversation.messages],
    )


def _sse_frame(event: str, data: dict) -> str:
    payload = json.dumps(jsonable_encoder(data), separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n"


def _stream_headers() -> dict[str, str]:
    return {
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }


@router.get("/intelligence/recent", response_model=list[RecentIntelligenceItemModel])
async def get_recent() -> list[RecentIntelligenceItemModel]:
    """Return the 20 most-recent ask/search sessions and chat conversations."""
    sessions = await list_recent(limit=20)
    conversations = await list_recent_conversations(limit=20)
    items = [
        RecentIntelligenceItemModel(
            id=s.id,
            mode=s.mode,
            query=s.query,
            preview=s.preview,
            status=s.status,
            updated_at=s.updated_at,
        )
        for s in sessions
    ] + [
        RecentIntelligenceItemModel(
            id=c.id,
            mode="chat",
            query=c.title,
            preview=c.preview,
            status=c.status,
            updated_at=c.updated_at,
        )
        for c in conversations
    ]
    items.sort(key=lambda item: item.updated_at, reverse=True)
    return items[:20]


@router.post(
    "/intelligence/sessions",
    response_model=IntelligenceSessionModel,
    status_code=202,
)
async def create(body: CreateSessionRequest, response: Response) -> IntelligenceSessionModel:
    """Find-or-create an ask/search session and kick off the worker when needed.

    Reuses an existing session for the same query rather than re-running; only a
    new query (or a previously failed one) defers a worker job. Returns 200 for a
    reused session and 202 when a job was started.
    """
    if body.mode not in _VALID_MODES:
        raise APIError("validation_error", f"mode must be one of {sorted(_VALID_MODES)}", 422)
    if not body.query.strip():
        raise APIError("validation_error", "query must not be empty", 422)

    session, should_run = await create_session(body.mode, body.query)
    if should_run:
        await run_intelligence_session.defer_async(session_id=str(session.id))
    else:
        response.status_code = 200
    return _to_model(session)


@router.get("/intelligence/sessions/{session_id}", response_model=IntelligenceSessionModel)
async def get(session_id: uuid.UUID) -> IntelligenceSessionModel:
    """Return a session by id — the poll target while it computes."""
    session = await get_session(session_id)
    if session is None:
        raise APIError("not_found", "session not found", 404)
    return _to_model(session)


@router.post(
    "/intelligence/sessions/{session_id}/redo",
    response_model=IntelligenceSessionModel,
    status_code=202,
)
async def redo(session_id: uuid.UUID) -> IntelligenceSessionModel:
    """Re-run an existing session: reset to pending and defer the worker again."""
    session = await redo_session(session_id)
    if session is None:
        raise APIError("not_found", "session not found", 404)
    await run_intelligence_session.defer_async(session_id=str(session.id))
    return _to_model(session)


@router.post(
    "/intelligence/chat/conversations",
    response_model=ChatConversationModel,
)
async def create_chat_conversation(body: CreateChatConversationRequest) -> ChatConversationModel:
    """Create a conversation, store the first user message, and run the agent."""
    try:
        conversation = await create_conversation(body.message)
    except ValueError as exc:
        raise APIError("validation_error", str(exc), 422) from exc
    return _to_chat_conversation_model(conversation)


@router.get(
    "/intelligence/chat/conversations/{conversation_id}",
    response_model=ChatConversationModel,
)
async def get_chat_conversation(conversation_id: uuid.UUID) -> ChatConversationModel:
    """Return one chat conversation with all stored messages."""
    conversation = await get_conversation(conversation_id)
    if conversation is None:
        raise APIError("not_found", "conversation not found", 404)
    return _to_chat_conversation_model(conversation)


@router.post("/intelligence/chat/conversations/stream")
async def create_chat_conversation_stream(
    body: CreateChatConversationRequest,
) -> StreamingResponse:
    """Create a conversation and stream the assistant turn over SSE."""
    if not body.message.strip():
        raise APIError("validation_error", "message must not be empty", 422)

    async def event_stream():
        async for item in stream_message(None, body.message):
            if item.event == "message_started":
                data = {
                    "conversation": _to_chat_conversation_model(item.data["conversation"]),
                    "user_message": _to_chat_message_model(item.data["user_message"]),
                }
            elif item.event in {"message_completed", "message_failed"}:
                data = {
                    "conversation": _to_chat_conversation_model(item.data["conversation"]),
                    "user_message": _to_chat_message_model(item.data["user_message"]),
                    "assistant_message": _to_chat_message_model(item.data["assistant_message"]),
                }
            else:
                data = item.data
            yield _sse_frame(item.event, data)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=_stream_headers(),
    )


@router.post(
    "/intelligence/chat/conversations/{conversation_id}/messages",
    response_model=SendChatMessageResponseModel,
)
async def post_chat_message(
    conversation_id: uuid.UUID,
    body: SendChatMessageRequest,
) -> SendChatMessageResponseModel:
    """Append a user message and store the assistant reply."""
    try:
        result = await send_message(conversation_id, body.message)
    except ValueError as exc:
        raise APIError("validation_error", str(exc), 422) from exc
    except ChatConversationNotFound as exc:
        raise APIError("not_found", str(exc), 404) from exc
    return SendChatMessageResponseModel(
        user_message=_to_chat_message_model(result.user_message),
        assistant_message=_to_chat_message_model(result.assistant_message),
        conversation=_to_chat_conversation_model(result.conversation),
    )


@router.post("/intelligence/chat/conversations/{conversation_id}/messages/stream")
async def post_chat_message_stream(
    conversation_id: uuid.UUID,
    body: SendChatMessageRequest,
) -> StreamingResponse:
    """Append a chat message and stream the assistant turn over SSE."""
    if not body.message.strip():
        raise APIError("validation_error", "message must not be empty", 422)
    if await get_conversation(conversation_id) is None:
        raise APIError("not_found", str(conversation_id), 404)

    async def event_stream():
        async for item in stream_message(conversation_id, body.message):
            if item.event == "message_started":
                data = {
                    "conversation": _to_chat_conversation_model(item.data["conversation"]),
                    "user_message": _to_chat_message_model(item.data["user_message"]),
                }
            elif item.event in {"message_completed", "message_failed"}:
                data = {
                    "conversation": _to_chat_conversation_model(item.data["conversation"]),
                    "user_message": _to_chat_message_model(item.data["user_message"]),
                    "assistant_message": _to_chat_message_model(item.data["assistant_message"]),
                }
            else:
                data = item.data
            yield _sse_frame(item.event, data)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=_stream_headers(),
    )


@router.post(
    "/intelligence/chat/conversations/{conversation_id}/messages/{message_id}/retry",
    response_model=SendChatMessageResponseModel,
)
async def retry_chat_message(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
) -> SendChatMessageResponseModel:
    """Retry a failed assistant message in place."""
    try:
        result = await retry_message(conversation_id, message_id)
    except ChatConversationNotFound as exc:
        raise APIError("not_found", str(exc), 404) from exc
    except ChatMessageNotFound as exc:
        raise APIError("not_found", str(exc), 404) from exc
    except ChatMessageNotRetryable as exc:
        raise APIError("conflict", str(exc), 409) from exc
    return SendChatMessageResponseModel(
        user_message=_to_chat_message_model(result.user_message),
        assistant_message=_to_chat_message_model(result.assistant_message),
        conversation=_to_chat_conversation_model(result.conversation),
    )


@router.post("/intelligence/chat", response_model=ChatResponseModel)
async def chat(body: ChatRequest) -> ChatResponseModel:
    """Compatibility wrapper that creates a durable conversation from the last user turn."""
    user_messages = [m for m in body.messages if m.role == "user"]
    if not user_messages:
        raise APIError("validation_error", "No user message found in messages list.", 422)

    conversation = await create_conversation(user_messages[-1].content)
    assistant = next(
        message
        for message in reversed(conversation.messages)
        if message.role == "assistant"
    )
    message = ChatMessageResponseModel(
        id=str(assistant.id),
        role=assistant.role,
        content=assistant.content,
        citations=[_to_citation_model(citation) for citation in assistant.citations],
    )
    return ChatResponseModel(message=message)
