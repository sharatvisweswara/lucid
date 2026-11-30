"""Recover native ingestion deliveries only after both worker and analysis leases expire."""

from sqlalchemy import text

from lucid.config import settings
from lucid.db import async_session


async def recover_stalled():
    async with async_session() as session, session.begin():
        jobs = (
            (
                await session.execute(
                    text("""
            SELECT j.id, j.task_name, j.abort_requested, j.attempts, d.id AS document_id,
                   d.status::text AS document_status, d.ingestion_understanding_run_id AS pin,
                   u.id AS run_id, u.status AS run_status,
                   EXISTS (SELECT 1 FROM procrastinate_jobs n WHERE n.status='todo'
                     AND n.queueing_lock=j.queueing_lock) AS replaced
            FROM procrastinate_jobs j
            LEFT JOIN procrastinate_workers w ON w.id=j.worker_id
            LEFT JOIN documents d ON d.id::text=j.args->>'document_id'
            LEFT JOIN understanding_runs u ON u.id::text=j.args->>'run_id'
                AND u.document_id=d.id AND u.request_generation::text=j.args->>'request_generation'
            WHERE j.queue_name='understanding' AND j.status='doing'
              AND j.task_name IN ('understand_document_by_id','bootstrap_required_understanding',
                                  'ingest_document_by_id',
                                    'ingest_url_by_id','reprocess_document_by_id')
              AND (w.id IS NULL OR w.last_heartbeat<now()-make_interval(secs=>:heartbeat))
              AND (u.status IS DISTINCT FROM 'running' OR u.started_at IS NULL
                   OR u.started_at<now()-make_interval(secs=>:lease))
            ORDER BY j.id LIMIT 32 FOR UPDATE OF j SKIP LOCKED
        """),
                    {
                        "heartbeat": settings.worker_stale_seconds,
                        "lease": settings.understanding_run_timeout_seconds + 30,
                    },
                )
            )
            .mappings()
            .all()
        )
        for job in jobs:
            analysis = job["task_name"] == "understand_document_by_id"
            args = {"job": job["id"], "doc": job["document_id"], "run": job["run_id"]}
            if job["replaced"] or not job["document_id"]:
                final = "aborted"
            elif analysis and job["run_status"] not in ("queued", "running"):
                final = {"succeeded": "succeeded", "failed": "failed", "partial": "failed"}.get(
                    job["run_status"], "aborted"
                )
            elif not analysis and (job["pin"] or job["document_status"] == "ready"):
                # Intake committed the next durable step before losing its worker.
                final = "succeeded"
            elif job["abort_requested"] or job["attempts"] >= 2:
                final = "aborted" if job["abort_requested"] else "failed"
                if analysis:
                    await session.execute(
                        text("""
                        UPDATE understanding_runs SET status=:status, finished_at=now()
                        WHERE id=:run AND status IN ('queued','running') AND
                          request_generation::text=(SELECT args->>'request_generation'
                                                    FROM procrastinate_jobs WHERE id=:job)
                    """),
                        {**args, "status": "cancelled" if job["abort_requested"] else "failed"},
                    )
                await session.execute(
                    text("""
                    UPDATE documents SET status='failed', error_message=:reason
                    WHERE id=:doc AND status IN ('pending','processing')
                      AND ingestion_understanding_run_id IS NOT DISTINCT FROM cast(:run AS uuid)
                      AND (cast(:run AS uuid) IS NULL OR EXISTS (
                          SELECT 1 FROM understanding_runs WHERE id=:run
                          AND request_generation::text=(SELECT args->>'request_generation'
                                                       FROM procrastinate_jobs WHERE id=:job)))
                """),
                    {**args, "reason": "Processing interrupted. Retry document analysis."},
                )
            else:
                await session.execute(
                    text("SELECT procrastinate_retry_job_v2(:job,now(),NULL,NULL,NULL)"), args
                )
                continue
            await session.execute(
                text(
                    "SELECT procrastinate_finish_job_v1(:job,"
                    "cast(:status AS procrastinate_job_status),false)"
                ),
                {**args, "status": final},
            )
