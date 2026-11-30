"""Consume source-proven Plaid Understanding jobs through native queue transitions."""

import asyncio
import os
from contextlib import suppress
from datetime import UTC, datetime, timedelta

from procrastinate.jobs import Status
from sqlalchemy import text

from lucid.activity.recording import native_job
from lucid.config import settings
from lucid.db import async_session
from lucid.ingest.policy import require_processing_policy
from lucid.streams.plaid_scope import SANDBOX, require_scope
from lucid.understanding.plaid_scope import PROVENANCE, SOURCE, admitted_run
from lucid.understanding.service import process_understanding
from lucid.workers import app

# Match the exact automatic payload and native locks. Manual, selective stage
# reruns and user-authored jobs in the general ingest queue cannot qualify.
FAMILY = (
    """
    FROM procrastinate_jobs j
    JOIN understanding_runs u ON j.args->>'run_id'=u.id::text
    """
    + SOURCE
    + """
    WHERE j.task_name='understand_document_by_id'
      AND j.args->>'document_id'=d.id::text
      AND j.args = jsonb_build_object('run_id',u.id::text,'document_id',d.id::text,
          'request_generation',j.args->'request_generation','requested_stage','all','class_ids',NULL)
      AND jsonb_typeof(j.args->'request_generation')='number'
      AND j.args->>'request_generation' ~ '^[1-9][0-9]{0,8}$'
      AND j.queueing_lock='understanding:'||u.id::text||':'||(j.args->>'request_generation')
      AND j.lock='understanding:'||d.id::text
      AND (j.queue_name=:prefix||replace(u.id::text,'-','') OR
           (j.queue_name='ingest' AND j.id=ANY(cast(:legacy as bigint[]))))
      AND """
    + PROVENANCE
)


def legacy_ids():
    if require_scope() != SANDBOX:
        return []
    return [int(v) for v in os.getenv("LUCID_SANDBOX_ANALYSIS_LEGACY_IDS", "").split(",") if v]


def parameters(profile, legacy):
    scope = require_scope()
    return {
        "profile": profile,
        "environment": scope.environment,
        "prefix": scope.analysis_prefix,
        "legacy": legacy if scope == SANDBOX else [],
    }


async def choose(profile, legacy):
    async with async_session() as session:
        return (
            await session.execute(
                text(
                    """SELECT j.id AS job,j.queue_name,u.id AS run,
            (j.args->>'request_generation')::int AS generation """
                    + FAMILY
                    + """
            AND j.status='todo' AND NOT j.abort_requested
            AND (j.scheduled_at IS NULL OR j.scheduled_at<=now())
            ORDER BY j.priority DESC,j.id LIMIT 64"""
                ),
                parameters(profile, legacy),
            )
        ).all()


async def claim(candidate, worker_id, profile, legacy):
    async with async_session() as session:
        ident = await session.scalar(
            text("""SELECT id FROM procrastinate_fetch_job_v2(
            ARRAY[cast(:queue AS varchar)],:worker)"""),
            {"queue": candidate.queue_name, "worker": worker_id},
        )
        if ident != candidate.job:
            return False
        confirmed = await session.scalar(
            text(
                "SELECT j.id "
                + FAMILY
                + """
              AND j.id=:job AND j.worker_id=:worker AND j.status='doing'"""
            ),
            {**parameters(profile, legacy), "job": ident, "worker": worker_id},
        )
        if confirmed != ident:
            return False
        await session.commit()
        return True


async def result(run, generation):
    async with async_session() as session:
        row = (
            await session.execute(
                text("""SELECT status,request_generation,finished_at
            FROM understanding_runs WHERE id=:run"""),
                {"run": run},
            )
        ).one_or_none()
    if row is None or row.request_generation != generation or row.status in ("stale", "disabled"):
        return Status.ABORTED
    if row.finished_at and row.status == "succeeded":
        return Status.SUCCEEDED
    if row.status in ("failed", "partial", "cancelled"):
        return Status.FAILED
    return None


async def execute(candidate, profile):
    # A crash may have committed a valid analysis before the native finish.
    status = await result(candidate.run, candidate.generation)
    token = native_job.set(candidate.job)
    try:
        if status is None:
            require_processing_policy({"processing_policy": "local_only"})
            await process_understanding(
                candidate.run,
                requested_stage="all",
                request_generation=candidate.generation,
                plaid_scope_profile=profile,
            )
            status = await result(candidate.run, candidate.generation)
        if status is None:
            async with async_session() as session:
                if not await admitted_run(session, candidate.run, profile):
                    status = Status.ABORTED
                else:
                    # A concurrent live Understanding request owns the domain fence.
                    # Defer the owned job to its private queue past that lease.
                    await app.job_manager.retry_job_by_id_async(
                        candidate.job,
                        datetime.now(UTC)
                        + timedelta(seconds=settings.understanding_run_timeout_seconds + 30),
                        queue=f"{require_scope().analysis_prefix}{candidate.run.hex}",
                    )
                    return
    except Exception:
        # Policy or execution errors must never declare a document analyzed.
        status = Status.FAILED
    finally:
        native_job.reset(token)
    await app.job_manager.finish_job_by_id_async(candidate.job, status, False)


async def recover(profile, legacy):
    async with async_session() as session, session.begin():
        # An authorized claim can lose its document/stream/run while the process
        # is down. Retire only our own native envelope after both leases expire.
        orphans = (
            (
                await session.execute(
                    text(
                        """
            SELECT j.id FROM procrastinate_jobs j
            LEFT JOIN understanding_runs u ON u.id::text=j.args->>'run_id'
            WHERE j.status='doing' AND j.task_name='understand_document_by_id'
              AND j.queueing_lock='understanding:'||(j.args->>'run_id')||':'||
                    (j.args->>'request_generation')
              AND j.lock='understanding:'||(j.args->>'document_id')
              AND (j.id=ANY(cast(:legacy AS bigint[])) OR
                   j.queue_name=:prefix||replace(j.args->>'run_id','-',''))
              AND NOT EXISTS (SELECT 1 FROM procrastinate_workers w WHERE w.id=j.worker_id
                  AND w.last_heartbeat>=now()-make_interval(secs=>:heartbeat))
              AND (u.status IS DISTINCT FROM 'running' OR u.started_at IS NULL OR
                  u.started_at<now()-make_interval(secs=>:runlease))
              AND (EXISTS (SELECT 1 FROM procrastinate_jobs n WHERE n.status='todo'
                    AND n.queueing_lock=j.queueing_lock)
                   OR NOT EXISTS (SELECT 1 FROM understanding_runs u """
                        + SOURCE
                        + """
                        WHERE u.id::text=j.args->>'run_id' AND """
                        + PROVENANCE
                        + """))
            FOR UPDATE OF j SKIP LOCKED"""
                    ),
                    {
                        **parameters(profile, legacy),
                        "heartbeat": settings.worker_stale_seconds,
                        "runlease": settings.understanding_run_timeout_seconds + 30,
                    },
                )
            )
            .scalars()
            .all()
        )
        for job in orphans:
            await session.execute(
                text("SELECT procrastinate_finish_job_v1(:id,'aborted',false)"), {"id": job}
            )
        rows = (
            await session.execute(
                text(
                    "SELECT j.id AS job,u.id AS run "
                    + FAMILY
                    + """
            AND j.status='doing'
            AND NOT EXISTS (SELECT 1 FROM procrastinate_workers w WHERE w.id=j.worker_id
                 AND w.last_heartbeat>=now()-make_interval(secs=>:heartbeat))
            AND (u.status!='running' OR u.started_at IS NULL OR
                 u.started_at<now()-make_interval(secs=>:runlease))
            AND NOT EXISTS(SELECT 1 FROM procrastinate_jobs n WHERE n.status='todo'
                           AND n.queueing_lock=j.queueing_lock)
            FOR UPDATE OF j SKIP LOCKED"""
                ),
                {
                    **parameters(profile, legacy),
                    "heartbeat": settings.worker_stale_seconds,
                    "runlease": settings.understanding_run_timeout_seconds + 30,
                },
            )
        ).all()
        for job, run in rows:
            await session.execute(
                text("""SELECT procrastinate_retry_job_v2(:job,now(),NULL,
                cast(:queue AS varchar),NULL)"""),
                {"job": job, "queue": f"{require_scope().analysis_prefix}{run.hex}"},
            )


async def serve(stop, worker_id, profile):
    legacy = legacy_ids()
    while not stop.is_set():
        await recover(profile, legacy)
        progressed = False
        for candidate in await choose(profile, legacy):
            if stop.is_set():
                break
            if await claim(candidate, worker_id, profile, legacy):
                await execute(candidate, profile)
                progressed = True
        if not progressed:
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=3)
