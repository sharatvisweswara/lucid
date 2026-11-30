"""Require evidence-matched Understanding before a document can be ready."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "a827c5b3e914"
down_revision = "c3d8f2a0e741"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("documents", sa.Column("ingestion_understanding_run_id", UUID(as_uuid=True)))
    # Freeze the two extractable classes and report contract at this revision. A
    # successful entities-only or summary-only attempt is insufficient by itself.
    op.execute("""
        WITH completed AS (
            SELECT DISTINCT ON (d.id) d.id AS document_id, u.id AS run_id
            FROM documents d
            JOIN evidence_versions e ON e.document_id=d.id AND e.generation=d.evidence_generation
            JOIN understanding_runs u ON u.document_id=d.id
                AND u.evidence_generation=d.evidence_generation
            WHERE d.status='ready' AND u.status='succeeded'
              AND u.report->>'status'='succeeded'
              AND u.report->'classification'->>'status'='succeeded'
              AND u.report->'entities'->>'status'='succeeded'
              AND u.report->'summary'->>'status'='succeeded'
              AND jsonb_typeof(u.report->'selected_classes')='array'
              AND u.report->'selected_classes'
                <@ '["finance","travel","commerce.order","travel.reservation"]'::jsonb
              AND jsonb_typeof(u.report->'extraction')='object'
              AND NOT EXISTS (
                  SELECT 1 FROM (VALUES ('commerce.order'),('travel.reservation')) AS c(id)
                  WHERE u.report->'selected_classes' ? c.id
                    AND u.report->'extraction'->c.id->>'status' IS DISTINCT FROM 'succeeded')
              AND NOT jsonb_path_exists(u.report->'extraction',
                  '$.* ? (!exists (@.status) || @.status != "succeeded")')
              AND NOT EXISTS (SELECT 1 FROM understanding_state state
                  WHERE state.document_id=d.id AND state.summary_stale)
              AND EXISTS (SELECT 1 FROM summaries s
                  WHERE s.document_id=d.id AND s.is_current
                    AND (nullif(s.summary,'') IS NOT NULL OR nullif(s.abstract,'') IS NOT NULL))
            ORDER BY d.id,u.created_at DESC,u.id DESC
        )
        UPDATE documents d SET ingestion_understanding_run_id=c.run_id
        FROM completed c WHERE d.id=c.document_id
    """)
    # lucid-migrate hands these retained sources to the regular ingestion queue
    # after the native queue schema exists. No private payloads enter job args.
    op.execute("""
        UPDATE documents
        SET status='processing', error_message='awaiting_required_understanding_backfill'
        WHERE status='ready' AND ingestion_understanding_run_id IS NULL
    """)
    # Old polls could time out after saving immutable evidence but before binding
    # a stream identity. Fail only orphaned placeholders whose *same* source
    # observation now has a different, canonical captured document.
    op.execute("""
        UPDATE documents d SET status='failed', error_message='superseded_source_capture'
        WHERE (d.status='processing' OR (d.status='failed'
                AND d.error_message='Interrupted at backup; review and reprocess.'))
          AND d.stream_id IS NULL AND d.external_id IS NULL
          AND d.error_message IS DISTINCT FROM 'awaiting_required_understanding_backfill'
          AND NOT EXISTS (SELECT 1 FROM chunks c WHERE c.document_id=d.id)
          AND EXISTS (SELECT 1 FROM source_observations o
            JOIN streams s ON s.id=o.stream_id AND s.kind::text='plaid'
            JOIN documents current ON current.stream_id=o.stream_id
              AND current.external_id=o.external_id AND current.id<>d.id
            JOIN source_observations linked ON linked.document_id=current.id
              AND linked.stream_id=o.stream_id AND linked.external_id=o.external_id
              AND linked.record_type='transaction' AND linked.id>=o.id
              AND linked.id::text=current.source_meta->>'source_observation_id'
            WHERE o.record_type='transaction'
               AND o.fingerprint=d.source_meta->>'observation_fingerprint'
              AND o.id::text=d.source_meta->>'source_observation_id')
    """)

    # Preserve interrupted by-ID intake if a native worker can still finish it.
    # Otherwise resume the retained source, or record an actionable failure when
    # there is no input left to process. A fresh installation has no native rows yet.
    op.execute("""
        DO $migration$ BEGIN
          IF to_regclass('public.procrastinate_jobs') IS NOT NULL THEN
            CREATE TEMP TABLE pending_native_intake ON COMMIT DROP AS
            SELECT DISTINCT args->>'document_id' AS document_id FROM procrastinate_jobs
            WHERE status IN ('todo','doing') AND NOT abort_requested AND task_name IN
                ('ingest_document_by_id','ingest_url_by_id','reprocess_document_by_id');
          ELSE
            CREATE TEMP TABLE pending_native_intake(document_id text) ON COMMIT DROP;
          END IF;
          UPDATE documents d SET status='processing'
            , error_message='awaiting_required_understanding_backfill'
          WHERE status IN ('pending','processing') AND ingestion_understanding_run_id IS NULL
            AND error_message IS DISTINCT FROM 'awaiting_required_understanding_backfill'
            AND NOT EXISTS (SELECT 1 FROM pending_native_intake j WHERE j.document_id=d.id::text)
            AND (d.raw_content IS NOT NULL OR d.normalized_content IS NOT NULL OR EXISTS (
                SELECT 1 FROM evidence_versions e WHERE e.document_id=d.id
                AND e.generation=d.evidence_generation));
          UPDATE documents d SET status='failed', error_message='source_unavailable'
          WHERE status IN ('pending','processing') AND ingestion_understanding_run_id IS NULL
            AND error_message IS DISTINCT FROM 'awaiting_required_understanding_backfill'
            AND NOT EXISTS (SELECT 1 FROM pending_native_intake j WHERE j.document_id=d.id::text);
        END $migration$;
    """)


def downgrade():
    # Older workers listen on ingest; keep their known tasks runnable and mark
    # unsupported bootstrap requests as explicitly retryable on the old version.
    op.execute("""
        DO $migration$ BEGIN
          IF to_regclass('public.procrastinate_jobs') IS NOT NULL THEN
            UPDATE procrastinate_jobs SET queue_name='ingest' WHERE queue_name='understanding'
              AND status='todo' AND task_name IN ('understand_document_by_id',
                'ingest_document_by_id','ingest_url_by_id','reprocess_document_by_id');
            PERFORM procrastinate_cancel_job_v1(id,false,false) FROM procrastinate_jobs
              WHERE queue_name='understanding' AND status='todo'
              AND task_name='bootstrap_required_understanding';
          END IF;
          UPDATE documents SET status='failed'
            , error_message='Processing interrupted. Retry document analysis.'
          WHERE status='processing' AND error_message='awaiting_required_understanding_backfill'
              AND ingestion_understanding_run_id IS NULL;
        END $migration$;
    """)
    op.drop_column("documents", "ingestion_understanding_run_id")
