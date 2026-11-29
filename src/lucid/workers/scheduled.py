"""Dedicated schedule dispatch and execution without starting ordinary queue services."""

import asyncio
import signal
from contextlib import suppress
from pathlib import Path

import procrastinate
from procrastinate.manager import JobManager
from procrastinate.worker import Worker
from sqlalchemy import text

from lucid.config import settings
from lucid.db import async_session, engine
from lucid.logging import setup_logging
from lucid.workers.schedules import register_tasks

DISPATCH = "scheduled-ai-dispatch"
EXECUTION = "scheduled-ai-execution"
HEARTBEAT = Path("/tmp/lucid-scheduled-ai.heartbeat")


class ScheduleJobManager(JobManager):
    async def prune_stalled_workers(self, seconds_since_heartbeat):
        # Procrastinate's startup pruning spans every queue. Domain recovery below
        # releases only stale deliveries from this service.
        return []


def build_app():
    connector = procrastinate.PsycopgConnector(
        conninfo=settings.database_url.replace("postgresql+psycopg://", "postgresql://"),
        min_size=0,
        max_size=6,
    )
    target = procrastinate.App(connector=connector)
    target.job_manager = ScheduleJobManager(connector)
    _, _, dispatch = register_tasks(target)
    return target, dispatch


async def recover_deliveries():
    """Release abandoned native locks. The domain claim owns model outcome classification."""
    async with async_session() as session, session.begin():
        await session.execute(
            text("""
            WITH abandoned AS (
                SELECT j.id FROM procrastinate_jobs j
                LEFT JOIN procrastinate_workers w ON w.id=j.worker_id
                WHERE j.status='doing' AND
                    ((j.queue_name='scheduled-ai-dispatch' AND j.task_name='schedule_ai_tick')
                     OR (j.queue_name='scheduled-ai-execution' AND
                         j.task_name IN ('run_scheduled_ai','run_scheduled_followup')))
                    AND (w.id IS NULL OR w.last_heartbeat < clock_timestamp()
                        - :timeout * interval '1 second')
                FOR UPDATE OF j SKIP LOCKED
            )
            SELECT procrastinate_finish_job_v1(id,'aborted',false) FROM abandoned
        """),
            {"timeout": max(90, settings.worker_stale_seconds)},
        )


async def monitor(workers, stop):
    # This session identifies the actual pair of native subscribers to Activity.
    async with engine.connect() as conn:
        while not stop.is_set():
            ids = [w.worker_id for w in workers]
            if all(ids):
                marker = f"lucid-schedules:{ids[0]}:{ids[1]}"
                await conn.execute(
                    text("SELECT set_config('application_name', :marker, false)"),
                    {"marker": marker},
                )
                live = await conn.scalar(
                    text("""
                    SELECT count(*) FROM procrastinate_workers WHERE id=ANY(:ids)
                    AND last_heartbeat >= clock_timestamp() - :stale * interval '1 second'
                """),
                    {"ids": ids, "stale": settings.worker_stale_seconds},
                )
                await conn.commit()
                if live == len(workers):
                    HEARTBEAT.touch()
            await recover_deliveries()
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=10)
        await conn.execute(text("RESET application_name"))
        await conn.commit()


async def serve():
    target, dispatch = build_app()
    stop = asyncio.Event()
    HEARTBEAT.unlink(missing_ok=True)
    async with target.open_async():
        workers = [
            Worker(
                target,
                queues=[queue],
                name=queue,
                concurrency=1,
                delete_jobs="always",
                install_signal_handlers=False,
                update_heartbeat_interval=settings.worker_heartbeat_seconds,
                stalled_worker_timeout=settings.worker_stale_seconds,
            )
            for queue in (DISPATCH, EXECUTION)
        ]

        def shutdown():
            stop.set()
            for worker in workers:
                worker.stop()

        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, shutdown)
        try:
            await recover_deliveries()
            await dispatch.func(timestamp=0)
            if not stop.is_set():
                async with asyncio.TaskGroup() as group:
                    group.create_task(monitor(workers, stop))
                    for worker in workers:
                        group.create_task(worker.run())
        finally:
            shutdown()
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.remove_signal_handler(sig)
            HEARTBEAT.unlink(missing_ok=True)


def main():
    setup_logging()
    asyncio.run(serve())


if __name__ == "__main__":
    main()
