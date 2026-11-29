"""Fenced attempt transitions. All model I/O happens outside database transactions."""

import asyncio
from datetime import timedelta

from sqlalchemy import select

from lucid.chat.turns import _append_event
from lucid.config import settings
from lucid.db import async_session
from lucid.models.knowledge import (
    ChatConversation,
    ChatMessage,
    ChatTurn,
    ScheduledAIAttempt,
    ScheduledAIRun,
)
from lucid.schedules.activity import emit_run_activity
from lucid.schedules.service import (
    ACTIVE,
    active,
    fail,
    get_now,
    get_run,
    one_schedule,
    run_view,
    valid_key,
)


class LostClaim(Exception):
    pass


async def change(s, r, a, status, *, code=None, result=None):
    now = get_now()
    turn = await s.get(ChatTurn, r.turn_id, with_for_update=True)
    convo = await s.get(ChatConversation, r.conversation_id)
    msg = await s.get(ChatMessage, r.assistant_message_id)
    a.status = r.status = status
    r.error_code = a.error_code = code
    turn.status = "failed" if status == "interrupted" else status
    turn.phase = status
    turn.error_code = code
    turn.error = code.replace("_", " ") if code else None
    turn.attempt = r.attempt
    convo.updated_at = turn.updated_at = now
    if status in ACTIVE:
        msg.content, msg.error, msg.citations, msg.tool_trace = "", None, None, None
        msg.status = "processing" if status == "running" else "pending"
        convo.status = "processing"
        convo.preview = ""
        turn.assistant_draft = ""
        turn.finished_at = None
        turn.started_at = now if status == "running" else None
        turn.procrastinate_job_id = a.job_id
        turn.deadline_at = now + timedelta(seconds=settings.chat_turn_timeout)
        await _append_event(
            s,
            turn,
            "turn_running" if status == "running" else "turn_queued",
            {"attempt": r.attempt},
        )
    else:
        a.finished_at = turn.finished_at = now
        if result is not None:
            answer, citations, coverage = result
            msg.content = turn.assistant_draft = answer
            msg.citations = citations
            msg.tool_trace = coverage.pop("_tool_trace", [])
            r.coverage = coverage
            convo.preview = " ".join(answer.split())[:160]
        msg.status = "ready" if status == "succeeded" else turn.status
        msg.error = turn.error
        convo.status = msg.status
        evt = {"succeeded": "message_completed", "cancelled": "message_cancelled"}.get(
            status, "message_failed"
        )
        await _append_event(s, turn, evt, {"error_code": code} if code else {})
    await emit_run_activity(s, r, status)


async def retry_run(run_id, key):
    key = valid_key(key)
    async with async_session() as s, s.begin():
        r = await get_run(s, run_id, True)
        earlier = await s.scalar(
            select(ScheduledAIAttempt.number).where(
                ScheduledAIAttempt.run_id == r.id, ScheduledAIAttempt.retry_key == key
            )
        )
        if earlier:
            return run_view(r)
        if r.status not in ("failed", "interrupted", "cancelled"):
            fail("not_retryable", "Only unsuccessful runs can be retried.")
        if r.schedule_id:
            await one_schedule(s, r.schedule_id, True)
            if await active(s, r.schedule_id):
                fail("schedule_busy", "Another run is active for this schedule.")
        convo = await s.get(ChatConversation, r.conversation_id, with_for_update=True)
        msg = await s.get(ChatMessage, r.assistant_message_id)
        if await s.scalar(
            select(ChatMessage.id)
            .where(ChatMessage.conversation_id == convo.id, ChatMessage.position > msg.position)
            .limit(1)
        ):
            fail(
                "conversation_continued",
                "This conversation has continued. Start a new run instead.",
            )
        r.attempt += 1
        a = ScheduledAIAttempt(run_id=r.id, number=r.attempt, status="queued", retry_key=key)
        s.add(a)
        await change(s, r, a, "queued")
        return run_view(r)


async def cancel_run(run_id):
    async with async_session() as s, s.begin():
        r = await get_run(s, run_id, True)
        if r.status == "cancelled":
            return run_view(r)
        if r.status not in ACTIVE:
            fail("not_cancellable", "Only active runs can be cancelled.")
        a = await s.get(ScheduledAIAttempt, (r.id, r.attempt))
        await change(s, r, a, "cancelled", code="cancelled")
        return run_view(r)


async def owned(s, id, number, claim):
    r = await get_run(s, id, True)
    a = await s.get(ScheduledAIAttempt, (id, number))
    if r.status != "running" or r.attempt != number or a is None or a.claim != claim:
        raise LostClaim
    return r, a


async def execute(id, number, job_id):
    from lucid.schedules.execution import execute_scheduled
    from lucid.schedules.profiles import ScheduleExecutionError

    async with async_session() as s, s.begin():
        r = await get_run(s, id, True)
        if r.status != "queued" or r.attempt != number:
            return
        a = await s.get(ScheduledAIAttempt, (id, number))
        a.job_id = job_id
        a.heartbeat_at = get_now()
        await change(s, r, a, "running")
        claim = a.claim
        snapshot, start, end, manifest = r.snapshot, r.window_start, r.window_end, r.manifest

    async def persist_manifest(new):
        async with async_session() as s, s.begin():
            r, _ = await owned(s, id, number, claim)
            if r.manifest is None or new.get("read_protocol") == 2:
                r.manifest = new
                if trace := new.get("current_tool_trace"):
                    message = await s.get(ChatMessage, r.assistant_message_id)
                    message.tool_trace = trace
                    returned = {i for event in trace for i in event["returned_document_ids"]}
                    r.coverage = {
                        **new.get("coverage", {}),
                        "tool_calls": len(trace),
                        "reviewed_count": len(returned),
                        "partial": True,
                    }
            return r.manifest

    async def mark_dispatched():
        async with async_session() as s, s.begin():
            r, a = await owned(s, id, number, claim)
            if a.dispatched_at is not None:
                if r.snapshot.get("read_protocol") == 2:
                    return
                raise LostClaim
            if r.manifest is None:
                raise ValueError("An evidence manifest is required before inference.")
            a.dispatched_at = get_now()

    async def heartbeat():
        while True:
            await asyncio.sleep(10)
            async with async_session() as s, s.begin():
                _, a = await owned(s, id, number, claim)
                a.heartbeat_at = get_now()

    pulse = asyncio.create_task(heartbeat())
    work = asyncio.create_task(
        execute_scheduled(
            snapshot=snapshot,
            window_start=start,
            window_end=end,
            manifest=manifest,
            persist_manifest=persist_manifest,
            mark_dispatched=mark_dispatched,
        )
    )
    result = None
    code = None
    try:
        async with asyncio.timeout(settings.chat_turn_timeout):
            done, _ = await asyncio.wait({pulse, work}, return_when=asyncio.FIRST_COMPLETED)
            if pulse in done:
                await pulse
            result = await work
    except LostClaim:
        return
    except ScheduleExecutionError as exc:
        code = exc.code
    except TimeoutError:
        code = "execution_timeout"
    except Exception:
        code = "execution_failed"
    finally:
        for task in (pulse, work):
            task.cancel()
        await asyncio.gather(pulse, work, return_exceptions=True)
    async with async_session() as s, s.begin():
        try:
            r, a = await owned(s, id, number, claim)
        except LostClaim:
            return
        if code:
            if a.dispatched_at and code in {
                "execution_failed",
                "execution_timeout",
                "model_endpoint_unavailable",
                "model_request_failed",
                "model_response_unavailable",
            }:
                await change(s, r, a, "interrupted", code="model_outcome_unknown")
            else:
                await change(s, r, a, "failed", code=code)
        else:
            await change(s, r, a, "succeeded", result=result)


async def recover(now=None):
    now = now or get_now()
    async with async_session() as s, s.begin():
        q = (
            select(ScheduledAIRun)
            .join(
                ScheduledAIAttempt,
                (ScheduledAIAttempt.run_id == ScheduledAIRun.id)
                & (ScheduledAIAttempt.number == ScheduledAIRun.attempt),
            )
            .where(
                ScheduledAIRun.status == "running",
                ScheduledAIAttempt.heartbeat_at < now - timedelta(seconds=90),
            )
            .limit(50)
            .with_for_update(of=ScheduledAIRun, skip_locked=True)
        )
        for r in await s.scalars(q):
            a = await s.get(ScheduledAIAttempt, (r.id, r.attempt))
            if a.dispatched_at or r.attempt >= 2:
                await change(
                    s,
                    r,
                    a,
                    "interrupted",
                    code="model_outcome_unknown" if a.dispatched_at else "worker_stopped",
                )
            else:
                a.status, a.error_code, a.finished_at = "interrupted", "worker_stopped", now
                r.attempt += 1
                new = ScheduledAIAttempt(run_id=r.id, number=r.attempt, status="queued")
                s.add(new)
                await change(s, r, new, "queued")
