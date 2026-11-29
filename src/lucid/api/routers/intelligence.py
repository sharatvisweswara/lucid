"""Intelligence endpoints — async ask/search sessions and durable chat."""

import asyncio
import json
import uuid
from time import monotonic

from fastapi import APIRouter, Header, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse

from lucid.api.errors import APIError
from lucid.api.schemas import (
    ChatConversationMessageModel,
    ChatConversationModel,
    ChatMessageResponseModel,
    ChatRequest,
    ChatResponseModel,
    ChatTurnModel,
    ChatTurnSubmissionModel,
    Citation,
    CreateChatConversationRequest,
    CreateChatTurnRequest,
    CreateSessionRequest,
    IntelligenceSessionModel,
    RecentIntelligenceItemModel,
    SendChatMessageRequest,
    SendChatMessageResponseModel,
)
from lucid.chat.service import (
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
from lucid.chat.turns import (
    ChatTurnConflict,
    ChatTurnNotCancellable,
    ChatTurnNotFound,
    ChatTurnNotRetryable,
    StoredChatTurn,
    create_turn,
    fail_turn,
    get_active_turn,
    get_conversation_turn_ids,
    get_turn,
    get_turn_submission,
    list_turn_events,
    request_cancellation,
    retry_turn,
)
from lucid.intelligence.service import (
    create_session,
    get_session,
    list_recent,
    redo_session,
)
from lucid.workers.chat import enqueue_chat_turn
from lucid.workers.intelligence import run_intelligence_session

router = APIRouter()

_VALID_MODES = {"ask", "search"}


def _to_model(s) -> IntelligenceSessionModel:
    """Map an ORM session row to its API model."""
    return IntelligenceSessionModel(
        id=s.id,
        mode=s.mode,
        query=s.query,
        scope=s.scope or None,
        preview=s.preview,
        status=s.status,
        result=s.result,
        error=s.error,
        updated_at=s.updated_at,
    )


def _to_citation_model(citation) -> Citation:
    return Citation.model_validate(citation, from_attributes=True)


def _to_chat_message_model(
    message,
    *,
    turn_id: uuid.UUID | None = None,
) -> ChatConversationMessageModel:
    return ChatConversationMessageModel(
        id=message.id,
        role=message.role,
        content=message.content,
        status=message.status,
        citations=[_to_citation_model(citation) for citation in (message.citations or [])],
        tool_trace=message.tool_trace,
        error=message.error,
        created_at=message.created_at,
        turn_id=turn_id,
    )


def _to_chat_turn_model(turn: StoredChatTurn) -> ChatTurnModel:
    return ChatTurnModel.model_validate(turn, from_attributes=True)


def _to_chat_conversation_model(
    conversation,
    *,
    active_turn: StoredChatTurn | None = None,
    message_turn_ids: dict[uuid.UUID, uuid.UUID] | None = None,
) -> ChatConversationModel:
    return ChatConversationModel(
        id=conversation.id,
        profile_id=getattr(conversation, "profile_id", None)
        or (getattr(conversation, "model_profile", None) or {}).get("id"),
        model_label=getattr(conversation, "model_label", None)
        or (getattr(conversation, "model_profile", None) or {}).get("label"),
        title=conversation.title,
        preview=conversation.preview,
        status=conversation.status,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=[
            _to_chat_message_model(
                message,
                turn_id=(message_turn_ids or {}).get(message.id),
            )
            for message in conversation.messages
        ],
        active_turn=_to_chat_turn_model(active_turn) if active_turn else None,
    )


def _to_turn_submission_model(
    submission,
    *,
    message_turn_ids: dict[uuid.UUID, uuid.UUID] | None = None,
) -> ChatTurnSubmissionModel:
    active_turn = (
        submission.turn
        if submission.turn.status in {"queued", "running", "cancel_requested"}
        else None
    )
    return ChatTurnSubmissionModel(
        turn=_to_chat_turn_model(submission.turn),
        conversation=_to_chat_conversation_model(
            submission.conversation,
            active_turn=active_turn,
            message_turn_ids=message_turn_ids
            or {submission.assistant_message.id: submission.turn.id},
        ),
        user_message=_to_chat_message_model(submission.user_message),
        assistant_message=_to_chat_message_model(submission.assistant_message),
    )


def _sse_frame(event: str, data: dict, *, event_id: int | None = None) -> str:
    payload = json.dumps(jsonable_encoder(data), separators=(",", ":"))
    prefix = f"id: {event_id}\n" if event_id is not None else ""
    return f"{prefix}event: {event}\ndata: {payload}\n\n"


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

    scope = (
        body.scope.model_dump(mode="json", by_alias=True, exclude_none=True) if body.scope else {}
    )
    session, should_run = await create_session(body.mode, body.query, scope)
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
    "/intelligence/chat/turns",
    response_model=ChatTurnSubmissionModel,
    status_code=202,
)
async def submit_chat_turn(
    body: CreateChatTurnRequest,
    response: Response,
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> ChatTurnSubmissionModel:
    """Persist and enqueue a durable chat turn."""

    try:
        submission = await create_turn(
            conversation_id=body.conversation_id,
            content=body.message,
            profile_id=body.profile_id,
            idempotency_key=idempotency_key,
        )
    except ValueError as exc:
        raise APIError("validation_error", str(exc), 422) from exc
    except ChatTurnNotFound as exc:
        raise APIError("not_found", str(exc), 404) from exc
    except ChatTurnConflict as exc:
        raise APIError("conflict", str(exc), 409) from exc

    if submission.turn.status == "queued" and submission.turn.procrastinate_job_id is None:
        try:
            await enqueue_chat_turn(str(submission.turn.id))
        except Exception as exc:  # noqa: BLE001 - persist queue availability as product state
            await fail_turn(
                submission.turn.id,
                error_code="queue_unavailable",
                error=str(exc),
            )
            refreshed = await get_turn_submission(submission.turn.id)
            assert refreshed is not None
            submission = refreshed

    response.headers["Location"] = f"/api/intelligence/chat/turns/{submission.turn.id}"
    return _to_turn_submission_model(submission)


@router.get(
    "/intelligence/chat/turns/{turn_id}",
    response_model=ChatTurnModel,
)
async def get_chat_turn(turn_id: uuid.UUID) -> ChatTurnModel:
    """Return durable status for one chat turn."""

    turn = await get_turn(turn_id)
    if turn is None:
        raise APIError("not_found", "turn not found", 404)
    return _to_chat_turn_model(turn)


async def _turn_event_payload(turn_id: uuid.UUID, event) -> dict:
    if event.event not in {"message_completed", "message_failed", "message_cancelled"}:
        return event.payload
    submission = await get_turn_submission(turn_id)
    if submission is None:
        return event.payload
    message_turn_ids = await get_conversation_turn_ids(submission.turn.conversation_id)
    return _to_turn_submission_model(
        submission,
        message_turn_ids=message_turn_ids,
    ).model_dump(mode="json")


@router.get("/intelligence/chat/turns/{turn_id}/events")
async def stream_chat_turn_events(
    turn_id: uuid.UUID,
    request: Request,
    after: int = 0,
) -> StreamingResponse:
    """Replay and follow persisted turn events without owning execution."""

    if await get_turn(turn_id) is None:
        raise APIError("not_found", "turn not found", 404)
    header_sequence = request.headers.get("Last-Event-ID")
    if header_sequence:
        try:
            after = max(after, int(header_sequence))
        except ValueError as exc:
            raise APIError("validation_error", "Last-Event-ID must be an integer", 422) from exc

    async def event_stream():
        sequence = after
        last_heartbeat = monotonic()
        while True:
            if await request.is_disconnected():
                return
            events = await list_turn_events(turn_id, after_sequence=sequence)
            for event in events:
                sequence = event.sequence
                payload = await _turn_event_payload(turn_id, event)
                yield _sse_frame(event.event, payload, event_id=event.sequence)
                if event.event in {
                    "message_completed",
                    "message_failed",
                    "message_cancelled",
                }:
                    return

            turn = await get_turn(turn_id)
            if turn is None or turn.status in {"succeeded", "failed", "cancelled"}:
                return
            if monotonic() - last_heartbeat >= 15:
                yield ": heartbeat\n\n"
                last_heartbeat = monotonic()
            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=_stream_headers(),
    )


@router.post(
    "/intelligence/chat/turns/{turn_id}/cancel",
    response_model=ChatTurnSubmissionModel,
    status_code=202,
)
async def cancel_chat_turn(turn_id: uuid.UUID) -> ChatTurnSubmissionModel:
    """Request cancellation for queued or running work."""

    try:
        cancellation = await request_cancellation(turn_id)
    except ChatTurnNotFound as exc:
        raise APIError("not_found", str(exc), 404) from exc
    except ChatTurnNotCancellable as exc:
        raise APIError("conflict", str(exc), 409) from exc

    if cancellation.job_id is not None:
        from lucid.workers import app as worker_app

        await worker_app.job_manager.cancel_job_by_id_async(
            cancellation.job_id,
            abort=cancellation.abort_running,
        )
    submission = await get_turn_submission(turn_id)
    assert submission is not None
    return _to_turn_submission_model(submission)


@router.post(
    "/intelligence/chat/turns/{turn_id}/retry",
    response_model=ChatTurnSubmissionModel,
    status_code=202,
)
async def retry_chat_turn(turn_id: uuid.UUID) -> ChatTurnSubmissionModel:
    """Requeue a failed or cancelled durable turn in place."""

    try:
        submission = await retry_turn(turn_id)
        await enqueue_chat_turn(str(turn_id))
    except ChatTurnNotFound as exc:
        raise APIError("not_found", str(exc), 404) from exc
    except ChatTurnNotRetryable as exc:
        raise APIError("conflict", str(exc), 409) from exc
    except ChatTurnConflict as exc:
        raise APIError("conflict", str(exc), 409) from exc
    except Exception as exc:  # noqa: BLE001 - surface queue failure on the same durable turn
        await fail_turn(turn_id, error_code="queue_unavailable", error=str(exc))
        refreshed = await get_turn_submission(turn_id)
        assert refreshed is not None
        submission = refreshed
    return _to_turn_submission_model(submission)


@router.post(
    "/intelligence/chat/conversations",
    response_model=ChatConversationModel,
)
async def create_chat_conversation(body: CreateChatConversationRequest) -> ChatConversationModel:
    """Create a conversation, store the first user message, and run the agent."""
    try:
        conversation = await create_conversation(body.message, profile_id=body.profile_id)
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
    active_turn = await get_active_turn(conversation_id)
    message_turn_ids = await get_conversation_turn_ids(conversation_id)
    return _to_chat_conversation_model(
        conversation,
        active_turn=active_turn,
        message_turn_ids=message_turn_ids,
    )


@router.post("/intelligence/chat/conversations/stream")
async def create_chat_conversation_stream(
    body: CreateChatConversationRequest,
) -> StreamingResponse:
    """Create a conversation and stream the assistant turn over SSE."""
    if not body.message.strip():
        raise APIError("validation_error", "message must not be empty", 422)

    async def event_stream():
        async for item in stream_message(None, body.message, profile_id=body.profile_id):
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

    from lucid.db import async_session
    from lucid.schedules.execution import bound_run

    async with async_session() as session:
        if await bound_run(session, conversation_id):
            raise APIError(
                "use_scheduled_conversation_turns",
                "Stream scheduled answers using the durable chat turns endpoint.",
                409,
            )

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
        message for message in reversed(conversation.messages) if message.role == "assistant"
    )
    message = ChatMessageResponseModel(
        id=str(assistant.id),
        role=assistant.role,
        content=assistant.content,
        citations=[_to_citation_model(citation) for citation in assistant.citations],
    )
    return ChatResponseModel(message=message)
