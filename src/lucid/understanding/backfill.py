"""Resume historical inputs without repeating valid analysis or acquiring sources again."""

from uuid import UUID

from sqlalchemy import update

from lucid.db import async_session
from lucid.models.knowledge import Document, DocumentStatus

PENDING = "awaiting_required_understanding_backfill"


# Native queue installation may follow the relational migration on a new backend.
# These operations are idempotent across multiple lucid-migrate invocations.
def enqueue_legacy_documents(connection):
    connection.execute("""
        UPDATE procrastinate_jobs SET queue_name='understanding'
        WHERE queue_name='ingest' AND status='todo'
          AND task_name IN ('understand_document_by_id','ingest_document_by_id',
                            'ingest_url_by_id','reprocess_document_by_id')
    """)
    connection.execute(
        """
        WITH resumable AS (
        SELECT DISTINCT ON (u.document_id) u.id, u.document_id, u.evidence_generation
        FROM understanding_runs u JOIN procrastinate_jobs j
          ON j.args->>'run_id'=u.id::text AND j.args->>'document_id'=u.document_id::text
          AND j.args->>'request_generation'=u.request_generation::text
        JOIN documents d ON d.id=u.document_id AND d.evidence_generation=u.evidence_generation
        WHERE d.status='processing' AND d.error_message=%s
          AND d.ingestion_understanding_run_id IS NULL
          AND u.status IN ('queued','running') AND j.task_name='understand_document_by_id'
          AND j.status IN ('todo','doing') AND NOT j.abort_requested
          AND coalesce(j.args->>'requested_stage','all')='all'
          AND (j.queue_name='understanding' OR j.queue_name IN (
            'upr-'||replace(u.id::text,'-',''), 'usb-'||replace(u.id::text,'-','')))
        ORDER BY u.document_id,u.created_at DESC,u.id DESC)
        UPDATE documents d SET ingestion_understanding_run_id=r.id, error_message=NULL
        FROM resumable r WHERE r.document_id=d.id AND r.evidence_generation=d.evidence_generation
          AND d.ingestion_understanding_run_id IS NULL AND d.status='processing'
          AND d.error_message='awaiting_required_understanding_backfill'
    """,
        (PENDING,),
    )
    connection.execute(
        """
        INSERT INTO procrastinate_jobs(queue_name,task_name,args,queueing_lock,lock,priority)
        SELECT 'understanding','bootstrap_required_understanding',
               jsonb_build_object('document_id',d.id::text),
               'required-backfill:'||d.id::text,'required-backfill:'||d.id::text,-1
        FROM documents d WHERE d.status='processing' AND d.error_message=%s
          AND d.ingestion_understanding_run_id IS NULL AND NOT EXISTS (
            SELECT 1 FROM procrastinate_jobs j WHERE j.lock='required-backfill:'||d.id::text
            AND j.status IN ('todo','doing'))
        ON CONFLICT DO NOTHING
    """,
        (PENDING,),
    )


async def bootstrap(document_id: str):
    from lucid.understanding.service import retry_understanding

    doc_id = UUID(document_id)
    try:
        await retry_understanding(doc_id, ingestion=True)
    except Exception as exc:
        # Store only a safe code, never the original error or source contents.
        code = str(exc) if isinstance(exc, ValueError) else ""
        if code not in {"source_unavailable", "source_changed"}:
            code = "Understanding could not start. Retry document analysis."
        async with async_session() as session, session.begin():
            await session.execute(
                update(Document)
                .where(
                    Document.id == doc_id,
                    Document.status == DocumentStatus.processing,
                    Document.ingestion_understanding_run_id.is_(None),
                    Document.error_message == PENDING,
                )
                .values(status=DocumentStatus.failed, error_message=code)
            )
        raise
