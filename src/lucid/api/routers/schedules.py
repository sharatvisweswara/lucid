"""Settings and run history for read-only scheduled AI jobs."""

from contextlib import suppress
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Header, Query, Response
from sqlalchemy import select

from lucid.api.errors import APIError
from lucid.db import async_session
from lucid.models.knowledge import AISchedule, ChatTurnEvent, ScheduledAIAttempt
from lucid.schedules import calendar, service
from lucid.schedules.profiles import list_profiles
from lucid.schedules.runner import cancel_run, retry_run
from lucid.schedules.schemas import (
    Definition,
    Recurrence,
    RunDetail,
    RunHistory,
    RunView,
    ScheduleView,
    SourceChoice,
)

router = APIRouter(prefix="/schedules", tags=["schedules"])


async def checked(coro):
    try:
        return await coro
    except ValueError as exc:
        raise APIError("invalid_schedule", str(exc), 422) from None


async def enqueue_if_ready(row):
    if row["status"] == "queued":
        from lucid.workers.schedules import enqueue, run_scheduled_ai

        # Commit already succeeded. The periodic reconciler will retry delivery.
        with suppress(Exception):
            await enqueue(run_scheduled_ai, row["id"], row["attempt"])
    return row


@router.get("", response_model=dict[str, list[ScheduleView]])
async def schedules():
    async with async_session() as s:
        rows = await s.scalars(
            select(AISchedule)
            .where(~AISchedule.archived)
            .order_by(AISchedule.created_at, AISchedule.id)
        )
        return {"items": [service.view(row) for row in rows]}


@router.post("", status_code=201, response_model=ScheduleView)
async def create(body: Definition):
    return await checked(service.save(body))


@router.get("/profiles")
async def profiles():
    from lucid.model_routing import pinned, resolve_step

    return {
        "items": [
            p for p in await list_profiles() if p.get("role", "general") in {"general", "legacy"}
        ],
        "default_profile_id": pinned(await resolve_step("schedules"))["id"],
    }


@router.get("/sources", response_model=dict[str, list[SourceChoice]])
async def sources():
    return {"items": await service.sources()}


@router.post("/preview", response_model=dict[str, list[datetime]])
async def preview(body: Recurrence):
    try:
        return {"occurrences": calendar.upcoming(body.cron, body.timezone, service.get_now(), 3)}
    except ValueError as exc:
        raise APIError("invalid_schedule", str(exc), 422) from None


@router.post("/test", status_code=202, response_model=RunView)
async def test_draft(body: Definition, key: str = Header(alias="Idempotency-Key")):
    return await enqueue_if_ready(await checked(service.manual(key, draft=body)))


@router.get("/runs", response_model=RunHistory)
async def runs(
    schedule_id: UUID | None = None,
    limit: int = Query(30, ge=1, le=100),
    before: str | None = None,
):
    return await service.history(schedule_id, limit, before)


@router.get("/runs/{id}", response_model=RunDetail)
async def detail(id: UUID):
    async with async_session() as s:
        r = await service.get_run(s, id)
        ats = await s.scalars(
            select(ScheduledAIAttempt)
            .where(ScheduledAIAttempt.run_id == id)
            .order_by(ScheduledAIAttempt.number)
        )
        starts = {
            event.payload["attempt"]: event.created_at
            for event in await s.scalars(
                select(ChatTurnEvent).where(
                    ChatTurnEvent.turn_id == r.turn_id, ChatTurnEvent.event == "turn_running"
                )
            )
        }
        return {
            **service.run_view(r),
            "attempts": [
                dict(
                    number=a.number,
                    status=a.status,
                    error_code=a.error_code,
                    created_at=a.created_at,
                    started_at=starts.get(a.number),
                    dispatched_at=a.dispatched_at,
                    finished_at=a.finished_at,
                )
                for a in ats
            ],
        }


@router.post("/runs/{id}/cancel", response_model=RunView)
async def cancel(id: UUID):
    return await cancel_run(id)


@router.post("/runs/{id}/retry", status_code=202, response_model=RunView)
async def retry(id: UUID, key: str = Header(alias="Idempotency-Key")):
    return await enqueue_if_ready(await retry_run(id, key))


@router.get("/{id}", response_model=ScheduleView)
async def definition(id: UUID):
    async with async_session() as s:
        return service.view(await service.one_schedule(s, id))


@router.put("/{id}", response_model=ScheduleView)
async def edit(id: UUID, body: Definition, expected: int | None = Header(None, alias="If-Match")):
    return await checked(service.save(body, id, expected))


@router.post("/{id}/pause", response_model=ScheduleView)
async def pause(id: UUID):
    return await service.set_state(id, "pause")


@router.post("/{id}/resume", response_model=ScheduleView)
async def resume(id: UUID):
    return await service.set_state(id, "resume")


@router.delete("/{id}", status_code=204)
async def archive(id: UUID):
    await service.set_state(id, "archive")
    return Response(status_code=204)


@router.post("/{id}/run", status_code=202, response_model=RunView)
async def run_now(id: UUID, key: str = Header(alias="Idempotency-Key")):
    return await enqueue_if_ready(await service.manual(key, schedule_id=id))
