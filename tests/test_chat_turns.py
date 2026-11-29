"""Tests for durable queued chat turns and their worker lifecycle."""

import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from lucid.chat.agent import ChatAgentResult, ChatAgentStreamUpdate
from lucid.chat.turns import (
    ChatTurnConflict,
    claim_turn,
    complete_turn,
    create_turn,
    finalize_cancelled,
    get_turn,
    list_turn_events,
    record_job_id,
    request_cancellation,
    retry_turn,
)
from lucid.models.knowledge import ChatTurn, ChatTurnEvent


def test_chat_turn_models_exist():
    assert ChatTurn.__tablename__ == "chat_turns"
    assert ChatTurnEvent.__tablename__ == "chat_turn_events"


async def test_create_turn_is_idempotent_and_persists_placeholder():
    key = str(uuid.uuid4())
    created = await create_turn(
        conversation_id=None,
        content="Remember this",
        idempotency_key=key,
    )
    repeated = await create_turn(
        conversation_id=None,
        content="Remember this",
        idempotency_key=key,
    )

    assert repeated.turn.id == created.turn.id
    assert created.turn.status == "queued"
    assert created.user_message.status == "ready"
    assert created.assistant_message.status == "pending"
    assert created.conversation.status == "processing"


async def test_conversation_allows_only_one_active_turn():
    first = await create_turn(
        conversation_id=None,
        content="First",
        idempotency_key=str(uuid.uuid4()),
    )

    with pytest.raises(ChatTurnConflict, match="active turn"):
        await create_turn(
            conversation_id=first.conversation.id,
            content="Second",
            idempotency_key=str(uuid.uuid4()),
        )


async def test_concurrent_idempotent_submits_return_one_turn():
    key = str(uuid.uuid4())
    first, second = await asyncio.gather(
        create_turn(conversation_id=None, content="Same request", idempotency_key=key),
        create_turn(conversation_id=None, content="Same request", idempotency_key=key),
    )

    assert first.turn.id == second.turn.id


async def test_concurrent_conversation_submits_accept_only_one():
    initial = await create_turn(
        conversation_id=None,
        content="Initial",
        idempotency_key=str(uuid.uuid4()),
    )
    await request_cancellation(initial.turn.id)

    results = await asyncio.gather(
        create_turn(
            conversation_id=initial.conversation.id,
            content="First contender",
            idempotency_key=str(uuid.uuid4()),
        ),
        create_turn(
            conversation_id=initial.conversation.id,
            content="Second contender",
            idempotency_key=str(uuid.uuid4()),
        ),
        return_exceptions=True,
    )

    assert sum(not isinstance(result, Exception) for result in results) == 1
    assert sum(isinstance(result, ChatTurnConflict) for result in results) == 1


async def test_turn_state_machine_records_replayable_terminal_event():
    submission = await create_turn(
        conversation_id=None,
        content="Question",
        idempotency_key=str(uuid.uuid4()),
    )
    execution = await claim_turn(submission.turn.id, job_id=41)
    assert execution is not None
    assert execution.transcript[-1].content == "Question"

    await complete_turn(
        submission.turn.id,
        content="Answer",
        citations=[],
        tool_trace=[],
    )

    turn = await get_turn(submission.turn.id)
    events = await list_turn_events(submission.turn.id)
    assert turn is not None
    assert turn.status == "succeeded"
    assert [event.event for event in events] == [
        "turn_queued",
        "turn_running",
        "message_completed",
    ]


async def test_record_job_id_accepts_worker_claim_race():
    submission = await create_turn(
        conversation_id=None,
        content="Fast worker",
        idempotency_key=str(uuid.uuid4()),
    )
    await claim_turn(submission.turn.id, job_id=41)

    assert await record_job_id(submission.turn.id, 41) is True
    assert await record_job_id(submission.turn.id, 99) is False


async def test_cancelled_turn_can_be_retried_in_place():
    submission = await create_turn(
        conversation_id=None,
        content="Question",
        idempotency_key=str(uuid.uuid4()),
    )
    cancelled = await request_cancellation(submission.turn.id)
    retried = await retry_turn(submission.turn.id)

    assert cancelled.turn.status == "cancelled"
    assert retried.turn.id == submission.turn.id
    assert retried.assistant_message.id == submission.assistant_message.id
    assert retried.turn.status == "queued"
    assert retried.assistant_message.status == "pending"


async def test_running_cancellation_is_acknowledged_by_worker_finalizer():
    submission = await create_turn(
        conversation_id=None,
        content="Stop this",
        idempotency_key=str(uuid.uuid4()),
    )
    await claim_turn(submission.turn.id, job_id=42)

    requested = await request_cancellation(submission.turn.id)
    cancelled = await finalize_cancelled(submission.turn.id)

    assert requested.turn.status == "cancel_requested"
    assert requested.abort_running is True
    assert cancelled.status == "cancelled"


async def test_retry_cursor_excludes_prior_terminal_attempt():
    from lucid.chat.turns import fail_turn

    submission = await create_turn(
        conversation_id=None,
        content="Try again",
        idempotency_key=str(uuid.uuid4()),
    )
    await claim_turn(submission.turn.id, job_id=43)
    await fail_turn(submission.turn.id, error_code="provider_unavailable", error="offline")
    retried = await retry_turn(submission.turn.id)
    retry_cursor = retried.turn.event_sequence

    await claim_turn(submission.turn.id, job_id=44)
    await complete_turn(
        submission.turn.id,
        content="Recovered",
        citations=[],
        tool_trace=[],
    )
    events = await list_turn_events(submission.turn.id, after_sequence=retry_cursor)

    assert [event.event for event in events] == ["turn_running", "message_completed"]


async def test_worker_completes_turn_after_request_independent_stream():
    from lucid.workers.chat import run_chat_turn_job

    submission = await create_turn(
        conversation_id=None,
        content="Queued question",
        idempotency_key=str(uuid.uuid4()),
    )

    async def fake_stream_chat_turn(**_kwargs):
        yield ChatAgentStreamUpdate(kind="thinking_started")
        yield ChatAgentStreamUpdate(kind="assistant_delta", content="Durable answer")
        yield ChatAgentStreamUpdate(
            kind="completed",
            result=ChatAgentResult(
                content="Durable answer",
                citation_document_ids=[],
                tool_trace=[],
            ),
        )

    context = SimpleNamespace(job=SimpleNamespace(id=91, attempts=0))
    with (
        patch("lucid.workers.chat.stream_chat_turn", fake_stream_chat_turn),
        patch("lucid.workers.chat._load_citations", new_callable=AsyncMock) as citations,
    ):
        citations.return_value = []
        await run_chat_turn_job(context, str(submission.turn.id))

    turn = await get_turn(submission.turn.id)
    assert turn is not None
    assert turn.status == "succeeded"
    assert turn.assistant_draft == "Durable answer"


async def test_worker_schedules_only_one_safe_pre_output_retry():
    from lucid.workers.chat import RetryableChatTurnError, run_chat_turn_job

    submission = await create_turn(
        conversation_id=None,
        content="Queued question",
        idempotency_key=str(uuid.uuid4()),
    )

    async def failing_stream_chat_turn(**_kwargs):
        if False:
            yield None
        raise ConnectionError("provider offline")

    context = SimpleNamespace(job=SimpleNamespace(id=92, attempts=0))
    with (
        patch("lucid.workers.chat.stream_chat_turn", failing_stream_chat_turn),
        pytest.raises(RetryableChatTurnError),
    ):
        await run_chat_turn_job(context, str(submission.turn.id))

    turn = await get_turn(submission.turn.id)
    assert turn is not None
    assert turn.status == "queued"
    assert turn.phase == "retry_scheduled"


async def test_worker_enforces_output_budget_with_stable_error(monkeypatch):
    from lucid.workers.chat import run_chat_turn_job

    submission = await create_turn(
        conversation_id=None,
        content="Be concise",
        idempotency_key=str(uuid.uuid4()),
    )
    monkeypatch.setattr("lucid.workers.chat.settings.chat_turn_max_output_chars", 5)

    async def oversized_stream(**_kwargs):
        yield ChatAgentStreamUpdate(kind="assistant_delta", content="too much output")

    context = SimpleNamespace(job=SimpleNamespace(id=93, attempts=0))
    with patch("lucid.workers.chat.stream_chat_turn", oversized_stream):
        await run_chat_turn_job(context, str(submission.turn.id))

    turn = await get_turn(submission.turn.id)
    assert turn is not None
    assert turn.status == "failed"
    assert turn.error_code == "output_budget_exceeded"


async def test_old_worker_and_expiry_cannot_end_retried_turn(monkeypatch):
    from datetime import UTC, datetime, timedelta

    from lucid.chat import turns
    from lucid.db import async_session

    submitted = await create_turn(
        conversation_id=None, content="Retry", idempotency_key=str(uuid.uuid4())
    )
    ident = submitted.turn.id
    original = await claim_turn(ident, job_id=41)
    async with async_session() as session, session.begin():
        (await session.get(ChatTurn, ident)).deadline_at = datetime.now(UTC) - timedelta(minutes=1)

    real_fail = turns.fail_turn

    async def retry_between_scan_and_lock(turn_id, **kwargs):
        await real_fail(turn_id, error_code="interrupted", error="Fixture interruption.")
        await retry_turn(turn_id)
        return await real_fail(turn_id, **kwargs)

    monkeypatch.setattr(turns, "fail_turn", retry_between_scan_and_lock)
    assert await turns.expire_overdue_turns() == []
    assert (await get_turn(ident)).status == "queued"
    with pytest.raises(ChatTurnConflict):
        await finalize_cancelled(ident, expected_attempt=original.turn.attempt)
    with pytest.raises(ChatTurnConflict):
        await real_fail(
            ident, expected_attempt=original.turn.attempt, error_code="old", error="old"
        )
    retried = await claim_turn(ident, job_id=42)
    assert retried.turn.attempt > original.turn.attempt
    with pytest.raises(ChatTurnConflict):
        await finalize_cancelled(ident, expected_attempt=original.turn.attempt)
    assert (await get_turn(ident)).status == "running"
