"""Run only authorized Plaid polls while the general worker is held.

Queue lifecycle goes through Procrastinate's PostgreSQL functions and JobManager.
Every fetch is transactional: a wrong job rolls back its native start event.
"""

import asyncio
import logging
import os
import signal
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path

from procrastinate.jobs import Status
from sqlalchemy import text

from lucid.activity.recording import native_job
from lucid.config import settings
from lucid.db import async_session, engine
from lucid.ingest.policy import require_processing_policy
from lucid.ingest.streams import plaid_client
from lucid.ingest.streams.plaid import poll_plaid_stream
from lucid.models.knowledge import Stream
from lucid.streams.plaid_scope import PRODUCTION, SANDBOX, require_scope
from lucid.streams.queue import can_sync, enqueue_stream_poll, scoped_poll_queue
from lucid.workers import app

# The independent scheduler consults native attempt times even when a provider
# failure did not advance the stream's successful checkpoint.
ELIGIBLE = """
    s.enabled AND s.kind::text='plaid' AND s.secret_id IS NOT NULL
    AND s.config->>'environment'=:environment AND s.config->>'profile'=:profile
    AND (:environment!='production' OR
        s.url='plaid:production:'||:profile||':'||(s.config->>'item_id'))
    AND jsonb_typeof(s.config->'account_ids')='array'
    AND s.config->>'item_id' IS NOT NULL
"""
NATIVE_FAMILY = """
    j.task_name='poll_stream' AND j.args=jsonb_build_object('stream_id',s.id::text)
    AND j.queueing_lock='poll:'||s.id::text
    AND (j.queue_name=:prefix||replace(s.id::text,'-','')
         OR (:legacy_scope AND j.queue_name='poll'))
"""
ACTIVE = "j.status IN ('todo','doing')"


def parameters(profile, **extras):
    scope = require_scope()
    return {
        "profile": profile,
        "environment": scope.environment,
        "prefix": scope.poll_prefix,
        "legacy_scope": scope == SANDBOX,
        **extras,
    }


def legacy_poll_id():
    if require_scope() != SANDBOX:
        return 0
    return int(os.getenv("LUCID_SANDBOX_LEGACY_JOB", "0"))


def configured_profile():
    scope = require_scope()
    if settings.plaid_environment != scope.environment:
        raise RuntimeError("Worker requires the selected Plaid environment")
    if scope == PRODUCTION and not settings.understanding_enabled:
        raise RuntimeError("Production Plaid sync requires local Understanding")
    require_processing_policy({"processing_policy": "local_only"})
    return plaid_client.profile()


async def schedule_due(profile, now):
    async with async_session() as session, session.begin():
        rows = await session.execute(
            text(f"""
            SELECT s.id FROM streams s WHERE {ELIGIBLE}
              AND NOT EXISTS (SELECT 1 FROM procrastinate_jobs j
                    WHERE {NATIVE_FAMILY} AND {ACTIVE})
              AND COALESCE(s.plaid_next_poll_at, GREATEST(s.last_polled_at, (
                  SELECT max(e.at) FROM procrastinate_jobs j
                  JOIN procrastinate_events e ON e.job_id=j.id AND e.type='started'
                  WHERE {NATIVE_FAMILY}
              )) + make_interval(secs=>s.poll_interval_seconds)) <= :now
            UNION ALL
            SELECT s.id FROM streams s WHERE {ELIGIBLE} AND s.last_polled_at IS NULL
              AND s.plaid_next_poll_at IS NULL
              AND NOT EXISTS (SELECT 1 FROM procrastinate_jobs j
                  WHERE {NATIVE_FAMILY} AND ({ACTIVE} OR EXISTS (
                     SELECT 1 FROM procrastinate_events e
                     WHERE e.job_id=j.id AND e.type='started')))
            """),
            parameters(profile, now=now),
        )
        for sid in rows.scalars():
            stream = await session.get(Stream, sid)
            if scoped_poll_queue(stream) and can_sync(stream):
                await enqueue_stream_poll(stream, session=session)


async def next_jobs(profile):
    async with async_session() as session:
        return (
            await session.execute(
                text(f"""
            SELECT j.id AS id,j.queue_name,s.id AS stream_id
            FROM procrastinate_jobs j JOIN streams s
              ON {NATIVE_FAMILY} WHERE {ELIGIBLE} AND j.status='todo'
              AND NOT j.abort_requested AND (j.scheduled_at IS NULL OR j.scheduled_at<=now())
            ORDER BY j.priority DESC,j.id
            """),
                parameters(profile),
            )
        ).all()


async def claim(expected, worker_id, profile):
    job_id, queue, sid = expected
    if queue == "poll" and job_id != legacy_poll_id():
        return False
    async with async_session() as session:
        # Validate inside the native claim transaction before committing *any*
        # state/Activity events. A legacy common queue may have a different head.
        result = (
            await session.execute(
                text("""
            SELECT id,task_name,args,queueing_lock FROM procrastinate_fetch_job_v2(
                ARRAY[cast(:q AS varchar)],:w)
            """),
                {"q": queue, "w": worker_id},
            )
        ).one()
        if (
            result.id != job_id
            or result.task_name != "poll_stream"
            or result.args != {"stream_id": str(sid)}
            or result.queueing_lock != f"poll:{sid}"
        ):
            return False
        if not await session.scalar(
            text(f"SELECT 1 FROM streams s WHERE s.id=:id AND {ELIGIBLE}"),
            parameters(profile, id=sid),
        ):
            return False
        await session.commit()
        return True


async def move_blocked_legacy(expected, profile):
    """A foreign common-queue head must never prevent a Sandbox activation.

    Both native operations commit together. Retain the cancelled original and
    preserve its args, lock, priority and schedule in the dedicated replacement.
    """
    job_id, queue, sid = expected
    if queue != "poll" or require_scope() != SANDBOX:
        return
    async with async_session() as session, session.begin():
        row = await session.scalar(
            text(f"""SELECT j.id FROM procrastinate_jobs j JOIN streams s
            ON {NATIVE_FAMILY} WHERE {ELIGIBLE} AND j.id=:id AND s.id=:sid
            AND j.queue_name='poll' AND j.status='todo' AND NOT j.abort_requested
            FOR UPDATE OF j"""),
            parameters(profile, id=job_id, sid=sid),
        )
        if row is None:
            return
        await session.execute(
            text("SELECT procrastinate_cancel_job_v1(:id,false,false)"), {"id": row}
        )
        await session.execute(
            text("""SELECT procrastinate_defer_jobs_v1(ARRAY[
            cast(row(cast(:q as varchar),j.task_name,j.priority,j.lock,j.queueing_lock,
                     j.args,j.scheduled_at) as procrastinate_job_to_defer_v1)])
            FROM procrastinate_jobs j WHERE j.id=:id AND j.status='cancelled'"""),
            {"id": row, "q": f"{require_scope().poll_prefix}{sid.hex}"},
        )


async def recover_stalled(profile, grace):
    # Native retry preserves the job id and records an actual retry. Never reap a
    # general-worker legacy row. The legacy bridge is restricted to an opt-in
    # known id captured during the installed cutover.
    legacy = legacy_poll_id()
    async with async_session() as session, session.begin():
        ids = (
            await session.execute(
                text(f"""
            SELECT j.id AS id,s.id AS stream_id, EXISTS (
                SELECT 1 FROM procrastinate_jobs n WHERE n.status='todo'
                AND n.queueing_lock=j.queueing_lock) AS replacement_waiting
            FROM procrastinate_jobs j JOIN streams s ON {NATIVE_FAMILY}
            LEFT JOIN procrastinate_workers w ON w.id=j.worker_id
            WHERE {ELIGIBLE} AND j.status='doing'
              AND (j.queue_name=:prefix||replace(s.id::text,'-','') OR j.id=:legacy)
              AND (w.id IS NULL OR w.last_heartbeat<now()-make_interval(secs=>:grace))
            FOR UPDATE OF j SKIP LOCKED
        """),
                parameters(profile, grace=grace, legacy=legacy),
            )
        ).all()
        for job_id, sid, replacement_waiting in ids:
            if replacement_waiting:
                await session.execute(
                    text("SELECT procrastinate_finish_job_v1(:id, 'aborted', false)"),
                    {"id": job_id},
                )
                continue
            await session.execute(
                text("""SELECT procrastinate_retry_job_v2(
                :id,now(),NULL,cast(:q AS varchar),NULL)"""),
                {"id": job_id, "q": f"{require_scope().poll_prefix}{sid.hex}"},
            )


async def execute(job, profile):
    job_id, _, sid = job
    token = native_job.set(job_id)
    status = Status.FAILED
    try:
        async with async_session() as session:
            stream = await session.get(Stream, sid)
        if (
            not stream
            or scoped_poll_queue(stream) is None
            or not can_sync(stream)
            or stream.config.get("profile") != profile
        ):
            status = Status.ABORTED
        else:
            before = stream.last_polled_at
            await poll_plaid_stream(stream, worker_environment=require_scope().environment)
            async with async_session() as session:
                updated = await session.get(Stream, sid)
            if (
                updated
                and updated.last_polled_at
                and updated.last_polled_at != before
                and not updated.last_error
            ):
                status = Status.SUCCEEDED
            elif updated is None or not updated.last_error:
                status = Status.ABORTED
    except Exception:
        logging.error("Plaid poll failed; inspect the stream's redacted status")
    finally:
        native_job.reset(token)
    await app.job_manager.finish_job_by_id_async(job_id, status, False)


async def serve(stop):
    profile = configured_profile()
    # A separate connection owns the singleton. Checking it at every heartbeat
    # makes container crashes and broken leases recoverable on restart.
    async with engine.connect() as lease, app.open_async():
        if not await lease.scalar(
            text("SELECT pg_try_advisory_lock(:k)"), {"k": require_scope().singleton}
        ):
            raise RuntimeError("Another worker for this Plaid environment is active")
        await lease.commit()
        worker_id = await app.job_manager.register_worker()

        async def heartbeat():
            while True:
                await lease.execute(text("SELECT 1"))
                await lease.commit()
                await app.job_manager.update_heartbeat(worker_id)
                Path(f"/tmp/lucid-{require_scope().environment}-worker.heartbeat").touch()
                await asyncio.sleep(settings.worker_heartbeat_seconds)

        async def dispatch():
            last_schedule = 0.0
            while not stop.is_set():
                if asyncio.get_running_loop().time() - last_schedule >= 30 or last_schedule == 0:
                    await recover_stalled(profile, settings.worker_stale_seconds)
                    await schedule_due(profile, datetime.now(UTC))
                    last_schedule = asyncio.get_running_loop().time()
                for job in await next_jobs(profile):
                    if stop.is_set():
                        break
                    if await claim(job, worker_id, profile):
                        await execute(job, profile)
                    else:
                        await move_blocked_legacy(job, profile)
                with suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=3)

        beats = asyncio.create_task(heartbeat())
        from lucid.workers.plaid_understanding import serve as analyze

        service = asyncio.create_task(dispatch())
        analysis = asyncio.create_task(analyze(stop, worker_id, profile))
        try:
            pending = {service, beats, analysis}
            while pending:
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
                if beats in done or (service.done() and analysis.done()):
                    break
        finally:
            for task in [service, beats, analysis]:
                task.cancel()
            await asyncio.gather(service, beats, analysis, return_exceptions=True)
            await app.job_manager.unregister_worker(worker_id)
            await lease.execute(
                text("SELECT pg_advisory_unlock(:k)"), {"k": require_scope().singleton}
            )
            await lease.commit()


async def main():
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    await serve(stop)


if __name__ == "__main__":
    # Provider/ORM logs may contain personal data. Record only a bounded status.
    logging.disable(logging.CRITICAL)
    try:
        asyncio.run(main())
    except Exception:
        raise SystemExit("Plaid worker stopped; check local settings and database") from None
