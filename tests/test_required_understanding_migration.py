"""Exercise the real old-schema upgrade and idempotent native queue handoff."""

import uuid

import psycopg
from alembic import command
from psycopg.types.json import Jsonb

from lucid.understanding.backfill import PENDING, enqueue_legacy_documents
from tests.test_entity_merge_migration import _alembic_database, _migration_database
from tests.test_lucid_identity_migration import _install_queue


def test_ready_requires_complete_current_source_and_retained_jobs_only():
    stage = {"status": "succeeded"}
    full = dict(
        status="succeeded",
        classification=stage,
        selected_classes=["finance"],
        extraction={},
        entities=stage,
        summary=stage,
    )
    with (
        _migration_database() as (database, url),
        _alembic_database(database) as config,
    ):
        command.upgrade(config, "c3d8f2a0e741")
        _install_queue(url)
        with psycopg.connect(url) as conn:

            def make_doc(
                report, *, status="succeeded", generation="current", current_summary=True
            ):
                doc = uuid.uuid4()
                conn.execute(
                    """
                    INSERT INTO documents(id,title,content_type,source_id,status,
                      evidence_generation)
                    SELECT %s,'Synthetic note','text/plain',id,'ready','current'
                    FROM sources WHERE name='note'
                """,
                    (doc,),
                )
                conn.execute(
                    """
                    INSERT INTO evidence_versions(id,document_id,generation,payload)
                    VALUES (%s,%s,'current','{}')
                """,
                    (uuid.uuid4(), doc),
                )
                if current_summary:
                    conn.execute(
                        """
                        INSERT INTO summaries(document_id,summary) VALUES (%s,'Synthetic.')
                    """,
                        (doc,),
                    )
                run = uuid.uuid4()
                if report is not None:
                    conn.execute(
                        """
                        INSERT INTO understanding_runs(id,document_id,evidence_generation,
                            policy_generation,status,report,attempt,request_generation)
                        VALUES (%s,%s,%s,'policy',%s,%s,1,1)
                    """,
                        (run, doc, generation, status, Jsonb(report)),
                    )
                return doc, run

            valid, valid_run = make_doc(full)
            active, active_run = make_doc({}, status="queued")
            incomplete = [
                make_doc(None)[0],
                make_doc({**full, "entities": {"status": "not_requested"}})[0],
                make_doc({**full, "selected_classes": ["commerce.order"]})[0],
                make_doc({**full, "extraction": {"commerce.order": {}}})[0],
                make_doc({**full, "selected_classes": ["unknown.class"]})[0],
                make_doc(full, generation="superseded")[0],
                make_doc(full, current_summary=False)[0],
            ]
            # The first capture was interrupted before binding the source identity.
            # A canonical later capture retained the same observation and evidence.
            stream, duplicate, unmatched = uuid.uuid4(), make_doc(None)[0], make_doc(None)[0]
            conn.execute(
                """
                INSERT INTO streams(id,kind,mode,url,enabled,poll_interval_seconds,
                  consecutive_failures)
                VALUES (%s,'plaid','capture','synthetic:plaid',true,300,0)
            """,
                (stream,),
            )
            observation = conn.execute(
                """
                INSERT INTO source_observations(stream_id,record_type,external_id,
                  fingerprint,payload,document_id)
                VALUES (%s,'transaction','synthetic','fingerprint','{}',%s) RETURNING id
            """,
                (stream, valid),
            ).fetchone()[0]
            meta = {"source_observation_id": observation, "observation_fingerprint": "fingerprint"}
            conn.execute(
                "UPDATE documents SET stream_id=%s, external_id='synthetic', source_meta=%s "
                "WHERE id=%s",
                (stream, Jsonb(meta), valid),
            )
            conn.execute(
                "UPDATE documents SET status='processing', source_meta=%s WHERE id=%s",
                (Jsonb(meta), duplicate),
            )
            conn.execute(
                "UPDATE documents SET status='processing', source_meta=%s WHERE id=%s",
                (Jsonb({**meta, "observation_fingerprint": "different"}), unmatched),
            )
            incomplete.append(unmatched)
            conn.execute(
                """
                INSERT INTO procrastinate_jobs(queue_name,task_name,args)
                VALUES ('ingest','understand_document_by_id',%s),
                       ('ingest','refresh_associations','{}'),
                       ('default','release_due_snoozes','{}')
            """,
                (
                    Jsonb(
                        dict(
                            run_id=str(active_run),
                            document_id=str(active),
                            requested_stage="all",
                            request_generation=1,
                        )
                    ),
                ),
            )
        command.upgrade(config, "a827c5b3e914")
        with psycopg.connect(url) as conn:
            enqueue_legacy_documents(conn)
            enqueue_legacy_documents(conn)
            rows = conn.execute("""
                SELECT id,status::text,ingestion_understanding_run_id,error_message FROM documents
            """).fetchall()
            result = {doc: (status, pin, error) for doc, status, pin, error in rows}
            assert result[valid] == ("ready", valid_run, None)
            assert result[active] == ("processing", active_run, None)
            assert result[duplicate] == ("failed", None, "superseded_source_capture")
            assert all(result[doc] == ("processing", None, PENDING) for doc in incomplete)
            jobs = conn.execute("""
                SELECT task_name,queue_name,count(*) FROM procrastinate_jobs GROUP BY 1,2
            """).fetchall()
            assert set(jobs) == {
                ("understand_document_by_id", "understanding", 1),
                ("bootstrap_required_understanding", "understanding", len(incomplete)),
                ("refresh_associations", "ingest", 1),
                ("release_due_snoozes", "default", 1),
            }
            assert conn.execute("SELECT count(*) FROM evidence_versions").fetchone()[0] == len(
                rows
            )
        command.downgrade(config, "c3d8f2a0e741")
        with psycopg.connect(url) as conn:
            assert (
                conn.execute(
                    "SELECT queue_name FROM procrastinate_jobs "
                    "WHERE task_name='understand_document_by_id'"
                ).fetchone()[0]
                == "ingest"
            )
            assert (
                conn.execute(
                    "SELECT count(*) FROM procrastinate_jobs "
                    "WHERE task_name='bootstrap_required_understanding' AND status='todo'"
                ).fetchone()[0]
                == 0
            )


async def test_worker_recovery_preserves_live_claims_and_other_queues():
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import text

    from lucid.db import async_session
    from lucid.models.knowledge import Document, DocumentStatus, Source, UnderstandingRun
    from lucid.workers.understanding_recovery import recover_stalled

    async with async_session() as session, session.begin():
        source = Source(name="synthetic-recovery")
        session.add(source)
        await session.flush()
        healthy = await session.scalar(
            text("INSERT INTO procrastinate_workers DEFAULT VALUES RETURNING id")
        )
        cases = {}
        for kind in ("expired", "fresh_lease", "healthy", "other_queue", "spent", "published"):
            doc = Document(
                title="Synthetic",
                source_id=source.id,
                content_type="text/plain",
                status=DocumentStatus.processing,
            )
            session.add(doc)
            await session.flush()
            now = datetime.now(UTC)
            run = UnderstandingRun(
                document_id=doc.id,
                evidence_generation="generation",
                policy_generation="policy",
                request_generation=1,
                status="succeeded" if kind == "published" else "running",
                started_at=now if kind == "fresh_lease" else now - timedelta(days=1),
            )
            session.add(run)
            await session.flush()
            doc.ingestion_understanding_run_id = run.id
            if kind == "published":
                doc.status = DocumentStatus.ready
            row = await session.scalar(
                text("""
                INSERT INTO procrastinate_jobs(queue_name,task_name,args,status,worker_id,attempts)
                VALUES (:queue,'understand_document_by_id',
                        jsonb_build_object('document_id',cast(:d AS text),
                          'run_id',cast(:r AS text),
                                           'request_generation',1),'doing',:worker,:attempts)
                RETURNING id
            """),
                {
                    "queue": "ingest" if kind == "other_queue" else "understanding",
                    "d": str(doc.id),
                    "r": str(run.id),
                    "worker": healthy if kind == "healthy" else None,
                    "attempts": 2 if kind == "spent" else 0,
                },
            )
            cases[kind] = (row, doc.id, run.id)

    await recover_stalled()
    await recover_stalled()
    async with async_session() as session:
        for kind, (job, document, run) in cases.items():
            status = await session.scalar(
                text("SELECT status FROM procrastinate_jobs WHERE id=:job"), {"job": job}
            )
            assert status == {"expired": "todo", "spent": "failed", "published": "succeeded"}.get(
                kind, "doing"
            )
            if kind == "spent":
                assert (await session.get(Document, document)).status == DocumentStatus.failed
                assert (await session.get(UnderstandingRun, run)).status == "failed"
