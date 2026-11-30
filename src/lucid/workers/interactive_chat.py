"""A persistent worker for user-submitted chat, independent of source and schedule jobs."""

import asyncio
import signal
from contextlib import suppress
from pathlib import Path

import procrastinate
from procrastinate.worker import Worker
from sqlalchemy import text

from lucid.chat.turns import (
    _cancel_locked,
    _fail_locked,
    _load_turn,
    expire_overdue_turns,
    list_unenqueued_turn_ids,
)
from lucid.config import settings
from lucid.db import async_session, engine
from lucid.logging import setup_logging
from lucid.workers.chat import INTERACTIVE_QUEUE, enqueue_chat_turn, run_chat_turn_job
from lucid.workers.isolated import IsolatedJobManager

HEARTBEAT = Path("/tmp/lucid-interactive-chat.heartbeat")


def build_app():
    connector = procrastinate.PsycopgConnector(
        conninfo=settings.database_url.replace("postgresql+psycopg://", "postgresql://"),
        min_size=0,
        max_size=4,
    )
    app = procrastinate.App(connector=connector)
    app.job_manager = IsolatedJobManager(connector)
    app.task(
        name="run_chat_turn",
        queue=INTERACTIVE_QUEUE,
        pass_context=True,
        retry=run_chat_turn_job.retry_strategy,
    )(run_chat_turn_job.func)
    return app


async def recover_deliveries():
    """Recover pre-claim deliveries. An interrupted model call needs a user retry."""
    async with async_session() as session, session.begin():
        rows = (
            await session.execute(
                text("""
            SELECT j.id, j.abort_requested, t.id AS turn_id
            FROM procrastinate_jobs j
            LEFT JOIN procrastinate_workers w ON w.id=j.worker_id
            LEFT JOIN chat_turns t ON t.id::text=j.args->>'turn_id'
                AND t.procrastinate_job_id=j.id
            WHERE j.queue_name=:queue AND j.task_name='run_chat_turn' AND j.status='doing'
                AND (w.id IS NULL OR w.last_heartbeat <
                    clock_timestamp() - :stale * interval '1 second')
            ORDER BY j.id LIMIT 32 FOR UPDATE OF j SKIP LOCKED
        """),
                {"queue": INTERACTIVE_QUEUE, "stale": settings.worker_stale_seconds},
            )
        ).all()
        for job in rows:
            turn = await _load_turn(session, job.turn_id, for_update=True) if job.turn_id else None
            native_status = "aborted"
            if turn is not None and turn.procrastinate_job_id == job.id:
                if turn.status == "succeeded":
                    native_status = "succeeded"
                if turn.status == "queued" and not job.abort_requested:
                    await session.execute(
                        text("SELECT procrastinate_retry_job_v2(:job,now(),NULL,NULL,NULL)"),
                        {"job": job.id},
                    )
                    continue
                if turn.status == "cancel_requested" or (
                    turn.status == "running" and job.abort_requested
                ):
                    await _cancel_locked(session, turn, commit=False)
                elif turn.status == "running":
                    await _fail_locked(
                        session,
                        turn,
                        "worker_interrupted",
                        "The chat worker stopped. Retry this turn.",
                        commit=False,
                    )
            await session.execute(
                text(
                    "SELECT procrastinate_finish_job_v1(:job,"
                    "cast(:status as procrastinate_job_status),false)"
                ),
                {"job": job.id, "status": native_status},
            )


async def reconcile(app):
    # One sweep per service interval. No timer jobs accumulate while Lucid is stopped.
    await expire_overdue_turns(interactive_queue=INTERACTIVE_QUEUE)
    await recover_deliveries()
    for ident in await list_unenqueued_turn_ids():
        try:
            await enqueue_chat_turn(str(ident), queue_app=app)
        except ValueError:
            # Expiration or cancellation can win between listing and the locked dispatch.
            continue


async def monitor(app, worker, stop):
    async with engine.connect() as connection:
        while not stop.is_set():
            if worker.worker_id is not None:
                await connection.execute(
                    text("SELECT set_config('application_name',:name,false)"),
                    {"name": f"lucid-interactive-chat:{worker.worker_id}"},
                )
                live = await connection.scalar(
                    text("""
                    SELECT EXISTS (SELECT FROM procrastinate_workers WHERE id=:id
                    AND last_heartbeat >= clock_timestamp() - :stale * interval '1 second')
                """),
                    {"id": worker.worker_id, "stale": settings.worker_stale_seconds},
                )
                await connection.commit()
                if live:
                    HEARTBEAT.touch()
                    # Multiple replicas may process turns, but only one runs each sweep.
                    leader = await connection.scalar(
                        text("SELECT pg_try_advisory_xact_lock(281004733)")
                    )
                    try:
                        if leader:
                            await reconcile(app)
                    finally:
                        await connection.commit()
                else:
                    HEARTBEAT.unlink(missing_ok=True)
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=10)
        await connection.execute(text("RESET application_name"))
        await connection.commit()


async def serve():
    app = build_app()
    stop = asyncio.Event()
    HEARTBEAT.unlink(missing_ok=True)
    async with app.open_async():
        worker = Worker(
            app,
            queues=[INTERACTIVE_QUEUE],
            name=INTERACTIVE_QUEUE,
            concurrency=1,
            delete_jobs="always",
            install_signal_handlers=False,
            update_heartbeat_interval=settings.worker_heartbeat_seconds,
            stalled_worker_timeout=settings.worker_stale_seconds,
        )

        def shutdown():
            stop.set()
            worker.stop()

        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, shutdown)
        try:
            async with asyncio.TaskGroup() as group:
                group.create_task(monitor(app, worker, stop))
                await worker.run()
                stop.set()
        finally:
            shutdown()
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.remove_signal_handler(sig)
            HEARTBEAT.unlink(missing_ok=True)


if __name__ == "__main__":
    setup_logging()
    asyncio.run(serve())
