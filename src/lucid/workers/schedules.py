"""Both standard and dedicated workers register the same schedule tasks on these two queues."""

from uuid import UUID

from sqlalchemy import select

from lucid.db import async_session
from lucid.models.knowledge import ScheduledAIRun
from lucid.schedules.runner import execute, recover
from lucid.schedules.service import tick
from lucid.workers import app
from lucid.workers.streams import _is_duplicate_queueing_lock


def register_tasks(target, *, periodic=True):
    @target.task(name="run_scheduled_ai", queue="scheduled-ai-execution", pass_context=True)
    async def run(context, run_id: str, attempt: int):
        await execute(UUID(run_id), attempt, context.job.id)

    @target.task(name="run_scheduled_followup", queue="scheduled-ai-execution", pass_context=True)
    async def follow(context, turn_id: str):
        from lucid.workers.chat import run_scheduled_followup

        await run_scheduled_followup(context, turn_id)

    @target.task(name="schedule_ai_tick", queue="scheduled-ai-dispatch")
    async def dispatch(timestamp: int):
        from lucid.workers.chat import reconcile_scheduled_followups

        await recover()
        await tick()
        async with async_session() as s:
            rows = (
                await s.execute(
                    select(ScheduledAIRun.id, ScheduledAIRun.attempt)
                    .where(ScheduledAIRun.status == "queued")
                    .order_by(ScheduledAIRun.created_at)
                    .limit(100)
                )
            ).all()
        for id, number in rows:
            await enqueue(run, id, number)
        await reconcile_scheduled_followups(queue_app=target)

    if periodic:
        target.periodic(cron="* * * * *")(dispatch)
    return run, follow, dispatch


async def enqueue(task, id, attempt):
    try:
        # One unattended generation at a time, including across worker replicas.
        await task.configure(
            lock="scheduled-ai:synthesis", queueing_lock=f"scheduled-ai:{id}:{attempt}"
        ).defer_async(run_id=str(id), attempt=attempt)
    except Exception as exc:
        if not _is_duplicate_queueing_lock(exc):
            raise


run_scheduled_ai, run_scheduled_followup, schedule_ai_tick = register_tasks(app, periodic=False)
