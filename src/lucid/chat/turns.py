"""Durable state transitions for queued chat turns."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from lucid.chat.agent import ChatAgentMessage
from lucid.chat.service import (
    StoredChatMessage,
    StoredConversation,
    _agent_message,
    _clean_message,
    _derive_title,
    _hydrate_conversation,
    _hydrate_message,
    _next_message_position,
    _preview_from_text,
)
from lucid.config import settings
from lucid.db import async_session
from lucid.models.knowledge import (
    ChatConversation,
    ChatMessage,
    ChatTurn,
    ChatTurnEvent,
    ScheduledAIRun,
)
from lucid.schedules.execution import bound_run, conversation_access

ACTIVE_TURN_STATUSES = ("queued", "running", "cancel_requested")
TERMINAL_TURN_STATUSES = ("succeeded", "failed", "cancelled")


class ChatTurnNotFound(Exception):
    pass


class ChatTurnConflict(Exception):
    pass


class ChatTurnNotRetryable(Exception):
    pass


class ChatTurnNotCancellable(Exception):
    pass


@dataclass
class StoredChatTurn:
    id: uuid.UUID
    conversation_id: uuid.UUID
    user_message_id: uuid.UUID
    assistant_message_id: uuid.UUID
    status: str
    attempt: int
    event_sequence: int
    procrastinate_job_id: int | None
    phase: str
    assistant_draft: str
    error_code: str | None
    error: str | None
    deadline_at: datetime
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    updated_at: datetime


@dataclass
class StoredChatTurnEvent:
    sequence: int
    event: str
    payload: dict[str, Any]
    created_at: datetime


@dataclass
class ChatTurnSubmission:
    turn: StoredChatTurn
    conversation: StoredConversation
    user_message: StoredChatMessage
    assistant_message: StoredChatMessage


@dataclass
class ChatTurnExecution:
    turn: StoredChatTurn
    transcript: list[ChatAgentMessage]


@dataclass
class CancellationRequest:
    turn: StoredChatTurn
    job_id: int | None
    abort_running: bool


def _hydrate_turn(row: ChatTurn) -> StoredChatTurn:
    return StoredChatTurn(
        id=row.id,
        conversation_id=row.conversation_id,
        user_message_id=row.user_message_id,
        assistant_message_id=row.assistant_message_id,
        status=row.status,
        attempt=row.attempt,
        event_sequence=row.event_sequence,
        procrastinate_job_id=row.procrastinate_job_id,
        phase=row.phase,
        assistant_draft=row.assistant_draft,
        error_code=row.error_code,
        error=row.error,
        deadline_at=row.deadline_at,
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
        updated_at=row.updated_at,
    )


def _hydrate_event(row: ChatTurnEvent) -> StoredChatTurnEvent:
    return StoredChatTurnEvent(
        sequence=row.sequence,
        event=row.event,
        payload=row.payload,
        created_at=row.created_at,
    )


async def _append_event(
    session,
    turn: ChatTurn,
    event: str,
    payload: dict[str, Any] | None = None,
) -> ChatTurnEvent:
    sequence = int(
        (
            await session.execute(
                select(func.coalesce(func.max(ChatTurnEvent.sequence) + 1, 1)).where(
                    ChatTurnEvent.turn_id == turn.id
                )
            )
        ).scalar_one()
    )
    row = ChatTurnEvent(
        turn_id=turn.id,
        sequence=sequence,
        event=event,
        payload=payload or {},
    )
    session.add(row)
    turn.event_sequence = sequence
    turn.updated_at = datetime.now(UTC)
    return row


def _turn_query(turn_id: uuid.UUID, *, for_update: bool = False):
    stmt = (
        select(ChatTurn)
        .options(
            joinedload(ChatTurn.user_message),
            joinedload(ChatTurn.assistant_message),
            joinedload(ChatTurn.conversation).joinedload(ChatConversation.messages),
        )
        .where(ChatTurn.id == turn_id)
    )
    return stmt.with_for_update(of=ChatTurn) if for_update else stmt


async def _load_turn(session, turn_id: uuid.UUID, *, for_update: bool = False) -> ChatTurn | None:
    result = await session.execute(_turn_query(turn_id, for_update=for_update))
    return result.unique().scalar_one_or_none()


async def _submission_from_row(row: ChatTurn) -> ChatTurnSubmission:
    return ChatTurnSubmission(
        turn=_hydrate_turn(row),
        conversation=_hydrate_conversation(row.conversation),
        user_message=_hydrate_message(row.user_message),
        assistant_message=_hydrate_message(row.assistant_message),
    )


async def get_turn(turn_id: uuid.UUID) -> StoredChatTurn | None:
    async with async_session() as session:
        row = await _load_turn(session, turn_id)
        if row:
            await conversation_access(session, await bound_run(session, row.conversation_id))
        return _hydrate_turn(row) if row else None


async def get_turn_submission(turn_id: uuid.UUID) -> ChatTurnSubmission | None:
    async with async_session() as session:
        row = await _load_turn(session, turn_id)
        if row:
            await conversation_access(session, await bound_run(session, row.conversation_id))
        return await _submission_from_row(row) if row else None


async def get_active_turn(conversation_id: uuid.UUID) -> StoredChatTurn | None:
    async with async_session() as session:
        row = (
            await session.execute(
                select(ChatTurn)
                .where(
                    ChatTurn.conversation_id == conversation_id,
                    ChatTurn.status.in_(ACTIVE_TURN_STATUSES),
                )
                .order_by(ChatTurn.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        return _hydrate_turn(row) if row else None


async def get_conversation_turn_ids(
    conversation_id: uuid.UUID,
) -> dict[uuid.UUID, uuid.UUID]:
    """Map assistant message ids to turn ids for UI retry controls."""

    async with async_session() as session:
        rows = await session.execute(
            select(ChatTurn.assistant_message_id, ChatTurn.id).where(
                ChatTurn.conversation_id == conversation_id
            )
        )
        return {assistant_message_id: turn_id for assistant_message_id, turn_id in rows}


async def list_turn_events(
    turn_id: uuid.UUID,
    *,
    after_sequence: int = 0,
) -> list[StoredChatTurnEvent]:
    async with async_session() as session:
        turn_exists = await session.scalar(
            select(ChatTurn.conversation_id).where(ChatTurn.id == turn_id)
        )
        if turn_exists:
            await conversation_access(session, await bound_run(session, turn_exists))
        if turn_exists is None:
            raise ChatTurnNotFound(str(turn_id))
        rows = (
            (
                await session.execute(
                    select(ChatTurnEvent)
                    .where(
                        ChatTurnEvent.turn_id == turn_id,
                        ChatTurnEvent.sequence > after_sequence,
                    )
                    .order_by(ChatTurnEvent.sequence)
                )
            )
            .scalars()
            .all()
        )
        return [_hydrate_event(row) for row in rows]


async def _new_turn_rows(session, conversation, cleaned, cleaned_key):
    next_position = await _next_message_position(session, conversation.id)
    user_message = ChatMessage(
        conversation_id=conversation.id,
        position=next_position,
        role="user",
        content=cleaned,
        status="ready",
    )
    assistant_message = ChatMessage(
        conversation_id=conversation.id,
        position=next_position + 1,
        role="assistant",
        content="",
        status="pending",
    )
    session.add_all([user_message, assistant_message])
    await session.flush()

    now = datetime.now(UTC)
    turn = ChatTurn(
        conversation_id=conversation.id,
        user_message_id=user_message.id,
        assistant_message_id=assistant_message.id,
        idempotency_key=cleaned_key,
        status="queued",
        phase="queued",
        deadline_at=now + timedelta(seconds=settings.chat_turn_timeout),
    )
    session.add(turn)
    return turn


async def create_scheduled_turn(
    session, *, content: str, idempotency_key: str, title: str, model_profile=None
) -> ChatTurn:
    """Create all four chat records inside the caller's run transaction."""
    conversation = ChatConversation(
        title=title[:160], preview="", status="processing", model_profile=model_profile
    )
    session.add(conversation)
    await session.flush()
    turn = await _new_turn_rows(session, conversation, _clean_message(content), idempotency_key)
    await session.flush()
    await _append_event(session, turn, "turn_queued", {"attempt": 0})
    return turn


async def create_turn(
    *,
    conversation_id: uuid.UUID | None,
    content: str,
    idempotency_key: str,
    profile_id: str | None = None,
) -> ChatTurnSubmission:
    cleaned = _clean_message(content)
    cleaned_key = idempotency_key.strip()
    if cleaned_key.startswith("scheduled-run/"):
        raise ValueError("Reserved idempotency key")
    if not cleaned_key or len(cleaned_key) > 128:
        raise ValueError("Idempotency-Key must contain 1-128 characters")

    async with async_session() as session:
        existing = (
            (
                await session.execute(
                    select(ChatTurn)
                    .options(
                        joinedload(ChatTurn.user_message),
                        joinedload(ChatTurn.assistant_message),
                        joinedload(ChatTurn.conversation).joinedload(ChatConversation.messages),
                    )
                    .where(ChatTurn.idempotency_key == cleaned_key)
                )
            )
            .unique()
            .scalar_one_or_none()
        )
        if existing is not None:
            if profile_id and (existing.conversation.model_profile or {}).get("id") != profile_id:
                raise ChatTurnConflict("This turn was submitted with a different model")
            await conversation_access(session, await bound_run(session, existing.conversation_id))
            if existing.user_message.content != cleaned or (
                conversation_id is not None and existing.conversation_id != conversation_id
            ):
                raise ChatTurnConflict("Idempotency-Key was already used for another turn")
            return await _submission_from_row(existing)

        from lucid.model_routing import new_general_profile, operator_default, pinned, resolve_step

        if conversation_id is None:
            choice = (
                await new_general_profile(profile_id)
                if profile_id
                else pinned(await resolve_step("chat", session=session))
            )
            conversation = ChatConversation(
                model_profile=choice,
                title=_derive_title(cleaned),
                preview="",
                status="processing",
            )
            session.add(conversation)
            await session.flush()
        else:
            conversation = (
                (
                    await session.execute(
                        select(ChatConversation)
                        .options(joinedload(ChatConversation.messages))
                        .where(ChatConversation.id == conversation_id)
                        .with_for_update(of=ChatConversation)
                    )
                )
                .unique()
                .scalar_one_or_none()
            )
            if conversation is None:
                raise ChatTurnNotFound(str(conversation_id))
            run = await bound_run(session, conversation_id)
            if profile_id and profile_id != (conversation.model_profile or {}).get("id"):
                raise ChatTurnConflict("Start a new conversation to choose another model.")
            if not conversation.model_profile and run is None:
                conversation.model_profile = pinned(operator_default("chat"))
            if run is not None:
                await conversation_access(session, run)
                if run.status != "succeeded":
                    raise ChatTurnConflict("Wait for the scheduled result before following up.")
            active = await session.scalar(
                select(ChatTurn.id).where(
                    ChatTurn.conversation_id == conversation_id,
                    ChatTurn.status.in_(ACTIVE_TURN_STATUSES),
                )
            )
            if active is not None:
                raise ChatTurnConflict("conversation already has an active turn")

        turn = await _new_turn_rows(session, conversation, cleaned, cleaned_key)
        try:
            await session.flush()
        except IntegrityError:
            # A concurrent request can pass the optimistic idempotency lookup
            # before the winner commits. Roll back our messages, then replay the
            # lookup so the winner is returned (or an active-turn conflict is
            # reported) without leaving an orphaned placeholder.
            await session.rollback()
            return await create_turn(
                conversation_id=conversation_id,
                content=cleaned,
                idempotency_key=cleaned_key,
                profile_id=profile_id,
            )
        await _append_event(session, turn, "turn_queued", {"attempt": 0})
        conversation.status = "processing"
        conversation.updated_at = func.now()

        await session.commit()

    stored = await get_turn_submission(turn.id)
    assert stored is not None
    return stored


async def record_job_id(turn_id: uuid.UUID, job_id: int) -> bool:
    async with async_session() as session:
        turn = await _load_turn(session, turn_id, for_update=True)
        if turn is None:
            return False
        if turn.procrastinate_job_id == job_id:
            # The worker may claim a very fast job before defer_async returns
            # to the API process. claim_turn already persisted the same id.
            return True
        if turn.status != "queued":
            return False
        turn.procrastinate_job_id = job_id
        turn.updated_at = datetime.now(UTC)
        await session.commit()
        return True


async def claim_turn(
    turn_id: uuid.UUID,
    job_id: int | None = None,
    *,
    scheduled: bool = False,
    registered: bool = False,
) -> ChatTurnExecution | None:
    async with async_session() as session:
        turn = await _load_turn(session, turn_id, for_update=True)
        if turn is None:
            raise ChatTurnNotFound(str(turn_id))
        run = await bound_run(session, turn.conversation_id)
        if (run is not None) != scheduled or (run is not None and run.turn_id == turn.id):
            return None
        if registered and turn.procrastinate_job_id != job_id:
            return None
        if turn.status != "queued" or (
            job_id is not None and turn.procrastinate_job_id not in (None, job_id)
        ):
            return None

        now = datetime.now(UTC)
        if turn.deadline_at <= now:
            await _fail_locked(
                session, turn, "turn_timeout", "overall chat turn deadline exceeded"
            )
            return None
        turn.status = "running"
        turn.phase = "starting"
        turn.attempt += 1
        turn.procrastinate_job_id = job_id or turn.procrastinate_job_id
        turn.started_at = now
        turn.updated_at = now
        turn.finished_at = None
        turn.error_code = None
        turn.error = None
        turn.assistant_message.status = "processing"
        turn.assistant_message.error = None
        turn.conversation.status = "processing"
        await _append_event(session, turn, "turn_running", {"attempt": turn.attempt})
        await session.commit()

        transcript = [
            _agent_message(message)
            for message in turn.conversation.messages
            if message.position <= turn.user_message.position
        ]
        return ChatTurnExecution(turn=_hydrate_turn(turn), transcript=transcript)


async def record_progress(
    turn_id: uuid.UUID,
    *,
    expected_attempt: int | None = None,
    event: str,
    payload: dict[str, Any] | None = None,
    phase: str | None = None,
    assistant_draft: str | None = None,
) -> bool:
    async with async_session() as session:
        turn = await _load_turn(session, turn_id, for_update=True)
        if turn is None:
            raise ChatTurnNotFound(str(turn_id))
        if expected_attempt is not None and turn.attempt != expected_attempt:
            raise ChatTurnConflict("This execution attempt has been superseded.")
        if turn.status != "running":
            return False
        if phase is not None:
            turn.phase = phase
        if assistant_draft is not None:
            turn.assistant_draft = assistant_draft
        turn.updated_at = datetime.now(UTC)
        await _append_event(session, turn, event, payload)
        await session.commit()
        return True


async def complete_turn(
    turn_id: uuid.UUID,
    *,
    expected_attempt: int | None = None,
    content: str,
    citations: list[dict],
    tool_trace: list[dict],
) -> StoredChatTurn:
    async with async_session() as session:
        turn = await _load_turn(session, turn_id, for_update=True)
        if turn is None:
            raise ChatTurnNotFound(str(turn_id))
        if expected_attempt is not None and turn.attempt != expected_attempt:
            raise ChatTurnConflict("This execution attempt has been superseded.")
        if turn.status == "cancel_requested":
            return await _cancel_locked(session, turn)
        if turn.status == "succeeded":
            return _hydrate_turn(turn)
        if turn.status != "running":
            raise ChatTurnConflict(f"cannot complete turn in {turn.status}")

        now = datetime.now(UTC)
        turn.status = "succeeded"
        turn.phase = "completed"
        turn.assistant_draft = content
        turn.finished_at = now
        turn.updated_at = now
        turn.assistant_message.content = content
        turn.assistant_message.status = "ready"
        turn.assistant_message.citations = citations
        turn.assistant_message.tool_trace = tool_trace
        turn.assistant_message.error = None
        turn.conversation.preview = _preview_from_text(content)
        turn.conversation.status = "ready"
        turn.conversation.updated_at = now
        await _append_event(session, turn, "message_completed")
        await session.commit()
        return _hydrate_turn(turn)


async def fail_turn(
    turn_id: uuid.UUID,
    *,
    expected_attempt: int | None = None,
    error_code: str,
    error: str,
    expired_by: datetime | None = None,
) -> StoredChatTurn:
    async with async_session() as session:
        turn = await _load_turn(session, turn_id, for_update=True)
        if turn is None:
            raise ChatTurnNotFound(str(turn_id))
        if expected_attempt is not None and (
            turn.attempt != expected_attempt or (turn.status == "queued" and expired_by is None)
        ):
            raise ChatTurnConflict("This execution attempt has been superseded.")
        if expired_by is not None and (
            turn.status not in ACTIVE_TURN_STATUSES or turn.deadline_at > expired_by
        ):
            raise ChatTurnConflict("This turn is no longer overdue.")
        if turn.status in TERMINAL_TURN_STATUSES:
            return _hydrate_turn(turn)
        if turn.status == "cancel_requested":
            return await _cancel_locked(session, turn)

        return await _fail_locked(session, turn, error_code, error)


async def _fail_locked(session, turn, error_code, error, *, commit=True):
    now = datetime.now(UTC)
    public_error = f"Chat failed: {' '.join(error.split()).strip() or 'unknown error'}"
    turn.status = "failed"
    turn.phase = "failed"
    turn.error_code = error_code
    turn.error = public_error
    turn.finished_at = now
    turn.updated_at = now
    turn.assistant_message.content = public_error
    turn.assistant_message.status = "failed"
    turn.assistant_message.error = public_error
    turn.conversation.preview = _preview_from_text(public_error)
    turn.conversation.status = "failed"
    turn.conversation.updated_at = now
    await _append_event(
        session,
        turn,
        "message_failed",
        {"error_code": error_code, "error": public_error},
    )
    if commit:
        await session.commit()
    return _hydrate_turn(turn)


async def schedule_automatic_retry(
    turn_id: uuid.UUID,
    *,
    expected_attempt: int | None = None,
    error_code: str,
    error: str,
) -> bool:
    async with async_session() as session:
        turn = await _load_turn(session, turn_id, for_update=True)
        if (
            turn is None
            or turn.status != "running"
            or (expected_attempt is not None and turn.attempt != expected_attempt)
        ):
            return False
        turn.status = "queued"
        turn.phase = "retry_scheduled"
        turn.assistant_draft = ""
        turn.error_code = error_code
        turn.error = error
        turn.assistant_message.status = "pending"
        turn.assistant_message.content = ""
        turn.assistant_message.error = None
        await _append_event(
            session,
            turn,
            "retry_scheduled",
            {"attempt": turn.attempt, "error_code": error_code},
        )
        await session.commit()
        return True


async def request_cancellation(turn_id: uuid.UUID) -> CancellationRequest:
    async with async_session() as session:
        turn = await _load_turn(session, turn_id, for_update=True)
        if turn is None:
            raise ChatTurnNotFound(str(turn_id))
        if await session.scalar(
            select(ScheduledAIRun.id).where(ScheduledAIRun.turn_id == turn_id)
        ):
            raise ChatTurnNotCancellable("Cancel this scheduled run from its history.")
        if turn.status == "queued":
            job_id = turn.procrastinate_job_id
            stored = await _cancel_locked(session, turn)
            return CancellationRequest(turn=stored, job_id=job_id, abort_running=False)
        if turn.status == "running":
            turn.status = "cancel_requested"
            turn.phase = "cancelling"
            turn.updated_at = datetime.now(UTC)
            await _append_event(session, turn, "turn_cancel_requested")
            await session.commit()
            return CancellationRequest(
                turn=_hydrate_turn(turn),
                job_id=turn.procrastinate_job_id,
                abort_running=True,
            )
        if turn.status == "cancel_requested":
            return CancellationRequest(
                turn=_hydrate_turn(turn),
                job_id=turn.procrastinate_job_id,
                abort_running=True,
            )
        raise ChatTurnNotCancellable(f"cannot cancel turn in {turn.status}")


async def _cancel_locked(session, turn: ChatTurn, *, commit=True) -> StoredChatTurn:
    now = datetime.now(UTC)
    turn.status = "cancelled"
    turn.phase = "cancelled"
    turn.finished_at = now
    turn.updated_at = now
    turn.error_code = "cancelled"
    turn.error = "Chat turn was cancelled."
    turn.assistant_message.content = ""
    turn.assistant_message.status = "cancelled"
    turn.assistant_message.error = turn.error
    turn.conversation.status = "cancelled"
    turn.conversation.updated_at = now
    await _append_event(session, turn, "message_cancelled")
    if commit:
        await session.commit()
    return _hydrate_turn(turn)


async def finalize_cancelled(
    turn_id: uuid.UUID, *, expected_attempt: int | None = None
) -> StoredChatTurn:
    async with async_session() as session:
        turn = await _load_turn(session, turn_id, for_update=True)
        if turn is None:
            raise ChatTurnNotFound(str(turn_id))
        if expected_attempt is not None and (
            turn.attempt != expected_attempt or turn.status == "queued"
        ):
            raise ChatTurnConflict("This execution attempt has been superseded.")
        if turn.status in TERMINAL_TURN_STATUSES:
            return _hydrate_turn(turn)
        if turn.status not in ("running", "cancel_requested"):
            raise ChatTurnNotCancellable(f"cannot finalize cancellation in {turn.status}")
        return await _cancel_locked(session, turn)


async def retry_turn(turn_id: uuid.UUID) -> ChatTurnSubmission:
    async with async_session() as session:
        turn = await _load_turn(session, turn_id, for_update=True)
        if turn is None:
            raise ChatTurnNotFound(str(turn_id))
        scheduled = await bound_run(session, turn.conversation_id)
        if scheduled:
            if scheduled.turn_id == turn.id or any(
                m.position > turn.assistant_message.position for m in turn.conversation.messages
            ):
                raise ChatTurnNotRetryable("Use the scheduled run history for this retry.")
            await conversation_access(session, scheduled)
        if turn.status not in ("failed", "cancelled"):
            raise ChatTurnNotRetryable(f"cannot retry turn in {turn.status}")
        active = await session.scalar(
            select(ChatTurn.id).where(
                ChatTurn.conversation_id == turn.conversation_id,
                ChatTurn.status.in_(ACTIVE_TURN_STATUSES),
                ChatTurn.id != turn.id,
            )
        )
        if active is not None:
            raise ChatTurnConflict("conversation already has an active turn")

        now = datetime.now(UTC)
        turn.status = "queued"
        turn.phase = "queued"
        turn.procrastinate_job_id = None
        turn.assistant_draft = ""
        turn.error_code = None
        turn.error = None
        turn.started_at = None
        turn.finished_at = None
        turn.updated_at = now
        turn.deadline_at = now + timedelta(seconds=settings.chat_turn_timeout)
        turn.assistant_message.content = ""
        turn.assistant_message.status = "pending"
        turn.assistant_message.citations = None
        turn.assistant_message.tool_trace = None
        turn.assistant_message.error = None
        turn.conversation.status = "processing"
        turn.conversation.preview = ""
        turn.conversation.updated_at = now
        await _append_event(session, turn, "turn_queued", {"retry": True})
        await session.commit()

    stored = await get_turn_submission(turn_id)
    assert stored is not None
    return stored


def _execution_lane(scheduled):
    predicate = (
        select(ScheduledAIRun.id)
        .where(ScheduledAIRun.conversation_id == ChatTurn.conversation_id)
        .exists()
    )
    if not scheduled:
        return ~predicate
    return (
        predicate
        & ~select(ScheduledAIRun.id).where(ScheduledAIRun.turn_id == ChatTurn.id).exists()
    )


async def list_unenqueued_turn_ids(*, scheduled: bool = False) -> list[uuid.UUID]:
    now = datetime.now(UTC)
    async with async_session() as session:
        return list(
            (
                await session.scalars(
                    select(ChatTurn.id).where(
                        ChatTurn.status == "queued",
                        _execution_lane(scheduled),
                        ChatTurn.procrastinate_job_id.is_(None),
                        ChatTurn.deadline_at > now,
                    )
                )
            ).all()
        )


async def list_stale_running_turn_ids() -> list[uuid.UUID]:
    """Return active workers that have not persisted progress recently."""

    stale_before = datetime.now(UTC) - timedelta(seconds=settings.chat_turn_stale_seconds)
    async with async_session() as session:
        return list(
            (
                await session.scalars(
                    select(ChatTurn.id).where(
                        ChatTurn.status.in_(("running", "cancel_requested")),
                        ChatTurn.updated_at <= stale_before,
                    )
                )
            ).all()
        )


async def expire_overdue_turns(
    *, scheduled: bool = False, interactive_queue: str | None = None
) -> list[uuid.UUID]:
    now = datetime.now(UTC)
    lane = (
        []
        if interactive_queue is None
        else [
            text(
                "NOT EXISTS (SELECT FROM procrastinate_jobs j "
                "WHERE j.id=chat_turns.procrastinate_job_id "
                "AND (j.queue_name<>:queue OR j.task_name<>'run_chat_turn'))"
            ).bindparams(queue=interactive_queue)
        ]
    )
    async with async_session() as session:
        candidates = (
            await session.execute(
                select(ChatTurn.id, ChatTurn.attempt).where(
                    *lane,
                    ChatTurn.status.in_(ACTIVE_TURN_STATUSES),
                    _execution_lane(scheduled),
                    ChatTurn.deadline_at <= now,
                )
            )
        ).all()
    expired = []
    for turn_id, attempt in candidates:
        try:
            await fail_turn(
                turn_id,
                expected_attempt=attempt,
                expired_by=now,
                error_code="turn_timeout",
                error="overall chat turn deadline exceeded",
            )
        except (ChatTurnConflict, ChatTurnNotFound):
            # A completion, deletion or manual retry won the row lock.
            continue
        expired.append(turn_id)
    return expired
