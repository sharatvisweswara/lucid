"""Procrastinate tasks for durable agentic chat turns."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import UTC, datetime
from time import monotonic

from procrastinate import RetryStrategy
from procrastinate.job_context import JobContext

from lucid.chat.agent import ChatAgentResult, stream_chat_turn
from lucid.chat.service import _load_citations
from lucid.chat.turns import (
    claim_turn,
    complete_turn,
    expire_overdue_turns,
    fail_turn,
    finalize_cancelled,
    list_stale_running_turn_ids,
    list_unenqueued_turn_ids,
    record_job_id,
    record_progress,
    schedule_automatic_retry,
)
from lucid.config import settings
from lucid.workers import app

log = logging.getLogger(__name__)

INTERACTIVE_QUEUE = "interactive-chat"
_DRAFT_FLUSH_SECONDS = 0.25
_DRAFT_FLUSH_CHARS = 1024


class RetryableChatTurnError(Exception):
    """A transient pre-output failure safe for one queue retry."""


class ChatTurnBudgetExceeded(Exception):
    """A deterministic execution budget stopped the turn."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _error_code(exc: BaseException) -> str:
    if isinstance(exc, ChatTurnBudgetExceeded):
        return exc.code
    name = type(exc).__name__.lower()
    if isinstance(exc, TimeoutError) or "timeout" in name:
        return "provider_timeout"
    if "connection" in name or "connect" in name:
        return "provider_unavailable"
    if "rate" in name and "limit" in name:
        return "provider_rate_limited"
    return "chat_run_failed"


def _is_transient_pre_output(exc: BaseException) -> bool:
    return _error_code(exc) in {
        "provider_timeout",
        "provider_unavailable",
        "provider_rate_limited",
    }


async def enqueue_chat_turn(turn_id: str, *, queue_app=None) -> int:
    """Defer one turn exactly once and persist the active job id."""

    from sqlalchemy import select, text

    from lucid.db import async_session
    from lucid.models.knowledge import ChatTurn
    from lucid.schedules.execution import bound_run

    async with async_session() as session:
        cid = await session.scalar(
            select(ChatTurn.conversation_id).where(ChatTurn.id == uuid_from_string(turn_id))
        )
        run = await bound_run(session, cid) if cid else None
    queue_app = app if queue_app is None else queue_app
    if run is not None:
        if run.turn_id == uuid_from_string(turn_id):
            raise ValueError("Dispatch the initial scheduled turn through its run.")
        deferrer = queue_app.configure_task(
            "run_scheduled_followup",
            queue="scheduled-ai-execution",
            queueing_lock=f"chat-turn:{turn_id}",
        )
    else:
        # The worker can claim only after both the job and its domain owner commit.
        async with async_session() as session, session.begin():
            turn = await session.get(ChatTurn, uuid_from_string(turn_id), with_for_update=True)
            if turn is None:
                raise ValueError("Chat turn no longer exists.")
            if turn.procrastinate_job_id is not None:
                return turn.procrastinate_job_id
            if turn.status != "queued" or turn.deadline_at <= datetime.now(UTC):
                raise ValueError("Chat turn is no longer eligible for dispatch.")
            conn = await session.connection()
            raw = await conn.get_raw_connection()
            turn.procrastinate_job_id = await queue_app.configure_task(
                "run_chat_turn",
                queue=INTERACTIVE_QUEUE,
                connection=raw.driver_connection,
                queueing_lock=f"chat-turn:{turn_id}:{turn.event_sequence}",
            ).defer_async(turn_id=turn_id)
            return turn.procrastinate_job_id
    try:
        job_id = await deferrer.defer_async(turn_id=turn_id)
    except Exception as exc:
        from lucid.workers.streams import _is_duplicate_queueing_lock

        if run is None or not _is_duplicate_queueing_lock(exc):
            raise
        async with async_session() as session:
            job_id = await session.scalar(
                text("""SELECT id FROM procrastinate_jobs
                WHERE queueing_lock=:lock AND task_name='run_scheduled_followup'
                AND queue_name='scheduled-ai-execution' AND args->>'turn_id'=:turn
                AND status IN ('todo','doing') ORDER BY id DESC LIMIT 1"""),
                {"lock": f"chat-turn:{turn_id}", "turn": turn_id},
            )
            if job_id is None:
                stored = await session.get(ChatTurn, uuid_from_string(turn_id))
                if stored is not None and stored.procrastinate_job_id is not None:
                    return stored.procrastinate_job_id
                raise
    recorded = await record_job_id(uuid_from_string(turn_id), job_id)
    if not recorded:
        await queue_app.job_manager.cancel_job_by_id_async(job_id, abort=False)
    return job_id


def uuid_from_string(value: str):
    import uuid

    return uuid.UUID(value)


@app.task(
    name="run_chat_turn",
    queue=INTERACTIVE_QUEUE,
    pass_context=True,
    retry=RetryStrategy(
        max_attempts=1,
        wait=5,
        retry_exceptions=(RetryableChatTurnError,),
    ),
)
async def run_chat_turn_job(context: JobContext, turn_id: str) -> None:
    """Execute one durable chat turn and persist progress independently of HTTP."""

    parsed_turn_id = uuid_from_string(turn_id)
    execution = await claim_turn(
        parsed_turn_id,
        context.job.id,
        registered=getattr(context.job, "queue", None) == INTERACTIVE_QUEUE,
    )
    if execution is None:
        log.info("chat turn %s was not queued; skipping duplicate delivery", turn_id)
        return

    log.info(
        "chat turn %s started conversation=%s job=%s attempt=%d",
        turn_id,
        execution.turn.conversation_id,
        context.job.id,
        execution.turn.attempt,
    )

    attempt = execution.turn.attempt
    draft = ""
    last_flushed_length = 0
    last_flush_at = monotonic()
    emitted_effect = False
    model_calls = 0
    tool_calls = 0
    result: ChatAgentResult | None = None
    remaining_seconds = max(
        0.0,
        (execution.turn.deadline_at - datetime.now(UTC)).total_seconds(),
    )

    try:
        async with asyncio.timeout(remaining_seconds):
            async for update in stream_chat_turn(
                conversation_id=str(execution.turn.conversation_id),
                messages=execution.transcript,
                allow_thinking=True,
            ):
                if update.kind == "model_request_started":
                    model_calls += 1
                    if model_calls > settings.chat_turn_max_model_calls:
                        raise ChatTurnBudgetExceeded(
                            "model_call_budget_exceeded",
                            f"model call budget exceeded ({settings.chat_turn_max_model_calls})",
                        )
                elif update.kind == "thinking_started":
                    await record_progress(
                        parsed_turn_id,
                        expected_attempt=attempt,
                        event="thinking_started",
                        phase="thinking",
                    )
                elif update.kind == "tool_call_started":
                    emitted_effect = True
                    tool_calls += 1
                    if tool_calls > settings.chat_turn_max_tool_calls:
                        raise ChatTurnBudgetExceeded(
                            "tool_call_budget_exceeded",
                            f"tool call budget exceeded ({settings.chat_turn_max_tool_calls})",
                        )
                    if not await record_progress(
                        parsed_turn_id,
                        expected_attempt=attempt,
                        event="tool_call_started",
                        phase=f"tool:{update.tool_name or 'unknown'}",
                        payload={
                            "tool_name": update.tool_name,
                            "arguments": update.tool_args,
                        },
                    ):
                        await finalize_cancelled(parsed_turn_id, expected_attempt=attempt)
                        return
                elif update.kind in ("tool_call_completed", "tool_call_failed"):
                    emitted_effect = True
                    payload = {
                        "tool_name": update.tool_name,
                        "arguments": update.tool_args,
                    }
                    if update.kind == "tool_call_completed":
                        payload["returned_document_ids"] = update.returned_document_ids or []
                    if not await record_progress(
                        parsed_turn_id,
                        expected_attempt=attempt,
                        event=update.kind,
                        phase="thinking",
                        payload=payload,
                    ):
                        await finalize_cancelled(parsed_turn_id, expected_attempt=attempt)
                        return
                elif update.kind == "assistant_delta":
                    emitted_effect = True
                    draft += update.content or ""
                    if len(draft) > settings.chat_turn_max_output_chars:
                        raise ChatTurnBudgetExceeded(
                            "output_budget_exceeded",
                            "output budget exceeded "
                            f"({settings.chat_turn_max_output_chars} chars)",
                        )
                    now = monotonic()
                    if (
                        now - last_flush_at >= _DRAFT_FLUSH_SECONDS
                        and len(draft) - last_flushed_length >= _DRAFT_FLUSH_CHARS
                    ):
                        if not await record_progress(
                            parsed_turn_id,
                            expected_attempt=attempt,
                            event="assistant_snapshot",
                            phase="answering",
                            payload={"content": draft},
                            assistant_draft=draft,
                        ):
                            await finalize_cancelled(parsed_turn_id, expected_attempt=attempt)
                            return
                        last_flush_at = now
                        last_flushed_length = len(draft)
                elif update.kind == "completed":
                    result = update.result

        if result is None:
            raise RuntimeError("Chat agent returned no terminal result.")
        if (
            result.total_tokens is not None
            and result.total_tokens > settings.chat_turn_max_total_tokens
        ):
            raise ChatTurnBudgetExceeded(
                "token_budget_exceeded",
                f"token budget exceeded ({settings.chat_turn_max_total_tokens})",
            )
        if (
            result.content != draft or len(draft) > last_flushed_length
        ) and not await record_progress(
            parsed_turn_id,
            expected_attempt=attempt,
            event="assistant_snapshot",
            phase="finalizing",
            payload={"content": result.content},
            assistant_draft=result.content,
        ):
            await finalize_cancelled(parsed_turn_id, expected_attempt=attempt)
            return

        citations = await _load_citations(result.citation_document_ids)
        await complete_turn(
            parsed_turn_id,
            expected_attempt=attempt,
            content=result.content,
            citations=citations,
            tool_trace=result.tool_trace,
        )
        log.info("chat turn %s succeeded job=%s", turn_id, context.job.id)
    except asyncio.CancelledError:
        await asyncio.shield(finalize_cancelled(parsed_turn_id, expected_attempt=attempt))
        log.info("chat turn %s cancelled job=%s", turn_id, context.job.id)
        raise
    except Exception as exc:  # noqa: BLE001 - classify and persist every provider failure
        deadline_exceeded = datetime.now(UTC) >= execution.turn.deadline_at
        code = "turn_timeout" if deadline_exceeded else _error_code(exc)
        # Model exceptions can include request/response bodies. Persist and log
        # only the failure class or a budget message generated by Lucid.
        safe_error = (
            str(exc)
            if isinstance(exc, ChatTurnBudgetExceeded)
            else {
                "provider_timeout": "The model provider timed out.",
                "provider_unavailable": "Could not reach the model provider.",
                "provider_rate_limited": "The model provider rate-limited this turn.",
                "turn_timeout": "The overall chat deadline elapsed.",
            }.get(code, "The model could not complete this turn.")
        )
        if (
            context.job.attempts == 0
            and not emitted_effect
            and not deadline_exceeded
            and _is_transient_pre_output(exc)
        ):
            if not await schedule_automatic_retry(
                parsed_turn_id,
                expected_attempt=attempt,
                error_code=code,
                error=safe_error,
            ):
                return
            log.warning("chat turn %s scheduled one automatic retry: %s", turn_id, code)
            raise RetryableChatTurnError(safe_error) from None
        await fail_turn(
            parsed_turn_id, expected_attempt=attempt, error_code=code, error=safe_error
        )
        log.warning("chat turn %s failed job=%s code=%s", turn_id, context.job.id, code)


# Kept registered for already-queued jobs in older installations. New workers
# reconcile active turns directly and do not generate one queued job per minute.
@app.task(name="reconcile_chat_turns", queue="chat")
async def reconcile_chat_turns(timestamp: int) -> None:
    """Expire overdue turns and recover turns committed before enqueue."""

    del timestamp
    expired = await expire_overdue_turns()
    for turn_id in expired:
        log.warning("chat turn %s exceeded its overall deadline", turn_id)

    for turn_id in await list_stale_running_turn_ids():
        log.warning(
            "chat turn %s has not persisted progress for %ss",
            turn_id,
            settings.chat_turn_stale_seconds,
        )

    for turn_id in await list_unenqueued_turn_ids():
        try:
            await enqueue_chat_turn(str(turn_id))
            log.info("re-enqueued chat turn %s during reconciliation", turn_id)
        except Exception:  # noqa: BLE001 - leave queued for the next reconciliation tick
            log.exception("failed to reconcile queued chat turn %s", turn_id)


async def run_scheduled_followup(context, turn_id: str) -> None:
    """Execute the existing turn within the original schedule's immutable evidence boundary."""
    from lucid.chat.turns import ChatTurnConflict
    from lucid.db import async_session
    from lucid.schedules.execution import answer_followup, bound_run
    from lucid.schedules.profiles import ScheduleExecutionError

    ident = uuid_from_string(turn_id)
    execution = await claim_turn(ident, context.job.id, scheduled=True)
    if execution is None:
        return
    attempt = execution.turn.attempt

    async def dispatch():
        if not await record_progress(
            ident, expected_attempt=attempt, event="thinking_started", phase="model_dispatched"
        ):
            await finalize_cancelled(ident, expected_attempt=attempt)
            raise ChatTurnConflict("Scheduled follow-up no longer owns its turn.")

    async def persist_scope(manifest):
        from lucid.models.knowledge import ChatTurn, ScheduledAIRun

        async with async_session() as session, session.begin():
            turn = await session.get(ChatTurn, ident, with_for_update=True)
            if not turn or turn.status != "running" or turn.attempt != attempt:
                raise ChatTurnConflict("Scheduled follow-up no longer owns its turn.")
            parent = await session.get(ScheduledAIRun, run.id, with_for_update=True)
            parent.manifest = manifest

    try:
        async with async_session() as session:
            run = await bound_run(session, execution.turn.conversation_id)
        seconds = max(0, (execution.turn.deadline_at - datetime.now(UTC)).total_seconds())
        async with asyncio.timeout(seconds):
            if run.manifest and run.manifest.get("read_protocol") == 2:
                text, citations, coverage = await answer_followup(
                    run, execution.transcript, dispatch, persist_scope
                )
            else:
                text, citations, coverage = await answer_followup(
                    run, execution.transcript, dispatch
                )
        await complete_turn(
            ident,
            expected_attempt=attempt,
            content=text,
            citations=citations,
            tool_trace=coverage.get("_tool_trace", []),
        )
    except asyncio.CancelledError:
        with contextlib.suppress(ChatTurnConflict):
            await asyncio.shield(
                fail_turn(
                    ident,
                    expected_attempt=attempt,
                    error_code="scheduled_followup_interrupted",
                    error="The worker stopped; the model request may have run.",
                )
            )
        raise
    except ChatTurnConflict:
        # A cancellation or later attempt owns the durable slot.
        return
    except Exception as exc:
        code = (
            exc.code
            if isinstance(exc, ScheduleExecutionError)
            else "scheduled_followup_interrupted"
        )
        try:
            await fail_turn(ident, expected_attempt=attempt, error_code=code, error=code)
        except ChatTurnConflict:
            return


async def reconcile_scheduled_followups(*, queue_app=None) -> None:
    await expire_overdue_turns(scheduled=True)
    for ident in await list_unenqueued_turn_ids(scheduled=True):
        try:
            await enqueue_chat_turn(str(ident), queue_app=queue_app)
        except Exception:
            log.warning("Scheduled follow-up remains queued for reconciliation")
