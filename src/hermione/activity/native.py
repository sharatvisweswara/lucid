"""Journal native queue transitions, in the queue's own short transaction.

The trigger is fail-open and copies only allowlisted UUID identifiers, never job
arguments or errors. Installation is idempotent after the native schema exists.
"""

TASK_NAMES = (
    "poll_stream",
    "process_url",
    "process_file",
    "process_note",
    "ingest_url_by_id",
    "ingest_document_by_id",
    "reprocess_document_by_id",
    "ingest_email_message",
    "understand_document_by_id",
    "refresh_associations",
)

NATIVE_SQL = """
-- Serialize allocation and commit order, including events emitted from native
-- source/setup transactions. IDs are allocated only after taking this lock;
-- otherwise sequence allocation before commit can create keyset pagination gaps.
ALTER TABLE activity_events ALTER COLUMN id DROP DEFAULT;
CREATE OR REPLACE FUNCTION hermione_activity_allocate_id() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(7429385012983);
    NEW.id := nextval('activity_events_id_seq');
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS hermione_activity_identifier ON activity_events;
CREATE TRIGGER hermione_activity_identifier BEFORE INSERT ON activity_events
FOR EACH ROW EXECUTE FUNCTION hermione_activity_allocate_id();

CREATE OR REPLACE FUNCTION hermione_activity_project_run() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO activity_runs(run_id, latest_event_id, job_id, terminal, updated_at)
    VALUES (NEW.run_id, NEW.id, NEW.job_id, NEW.stage = 'result', NEW.occurred_at)
    ON CONFLICT (run_id) DO UPDATE SET latest_event_id = EXCLUDED.latest_event_id,
        job_id = EXCLUDED.job_id, terminal = EXCLUDED.terminal,
        updated_at = EXCLUDED.updated_at
    WHERE activity_runs.latest_event_id < EXCLUDED.latest_event_id;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS hermione_activity_projection ON activity_events;
CREATE TRIGGER hermione_activity_projection AFTER INSERT ON activity_events
FOR EACH ROW EXECUTE FUNCTION hermione_activity_project_run();

CREATE OR REPLACE FUNCTION hermione_activity_queue_event() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    category_value text;
    status_value text;
    stage_value text;
    title_value text;
    message_value text;
    sid text;
    did text;
    previous_timeout text;
    source_label text;
    document_label text;
BEGIN
    IF TG_OP = 'DELETE' THEN NEW := OLD; NEW.status := 'aborted'; END IF;
    IF NEW.task_name NOT IN ('poll_stream', 'process_url', 'process_file', 'process_note',
        'ingest_url_by_id', 'ingest_document_by_id', 'reprocess_document_by_id',
        'ingest_email_message', 'understand_document_by_id', 'refresh_associations')
        THEN RETURN NEW; END IF;
    IF TG_OP = 'UPDATE' AND OLD.status = NEW.status THEN RETURN NEW; END IF;
    category_value := CASE WHEN NEW.task_name = 'poll_stream' THEN 'sync' ELSE 'processing' END;
    IF NEW.status = 'todo' THEN
        status_value := 'queued'; stage_value := 'queue'; title_value := 'Waiting for worker';
        message_value := 'Work is durably queued for a worker.';
    ELSIF NEW.status = 'doing' THEN
        status_value := 'running'; stage_value := 'worker'; title_value := 'Worker started';
        message_value := 'A native queue worker started this job.';
    ELSE
        IF EXISTS (SELECT 1 FROM activity_events WHERE run_id = 'job:' || NEW.id::text
            AND stage = 'result' AND id = (SELECT max(id) FROM activity_events
                WHERE run_id = 'job:' || NEW.id::text)) THEN RETURN NEW; END IF;
        stage_value := 'result'; title_value := 'Work stopped';
        status_value := CASE WHEN NEW.status = 'failed' THEN 'failed' ELSE 'interrupted' END;
        message_value := CASE WHEN NEW.status = 'failed'
            THEN 'Worker job failed. Check source settings before retrying.'
            ELSE 'Job stopped without a confirmed outcome. Check worker availability.' END;
    END IF;
    sid := NEW.args->>'stream_id'; did := NEW.args->>'document_id';
    IF sid !~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
        THEN sid := NULL; END IF;
    IF did !~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
        THEN did := NULL; END IF;
    previous_timeout := current_setting('lock_timeout');
    PERFORM set_config('lock_timeout', '150ms', true);
    SELECT left(regexp_replace(regexp_replace(regexp_replace(coalesce(title, kind::text),
        '[[:alpha:]][[:alnum:]+.-]*://[^[:space:]]+', '[link]', 'gi'),
        '[?][^[:space:]]+', '[query]', 'g'), '[[:space:][:cntrl:]]+', ' ', 'g'), 160)
        INTO source_label FROM streams WHERE id = sid::uuid;
    SELECT left(regexp_replace(regexp_replace(regexp_replace(title,
        '[[:alpha:]][[:alnum:]+.-]*://[^[:space:]]+', '[link]', 'gi'),
        '[?][^[:space:]]+', '[query]', 'g'), '[[:space:][:cntrl:]]+', ' ', 'g'), 160)
        INTO document_label FROM documents WHERE id = did::uuid;
    INSERT INTO activity_events(run_id, job_id, category, status, stage, title, message,
        stream_id, document_id, source_name, document_title, counts)
    VALUES ('job:' || NEW.id::text, NEW.id, category_value, status_value, stage_value,
        title_value, message_value, sid, did, source_label, document_label, '{}'::jsonb);
    PERFORM set_config('lock_timeout', previous_timeout, true);
    RETURN NEW;
EXCEPTION WHEN OTHERS THEN
    -- Telemetry must not prevent the native job transition or abort its transaction.
    RETURN NEW;
END;
$$;
DO $$ BEGIN
    IF to_regclass('procrastinate_jobs') IS NOT NULL THEN
        DROP TRIGGER IF EXISTS hermione_activity_queue ON procrastinate_jobs;
        CREATE TRIGGER hermione_activity_queue AFTER INSERT OR UPDATE OF status OR DELETE
            ON procrastinate_jobs FOR EACH ROW EXECUTE FUNCTION hermione_activity_queue_event();
    END IF;
END $$;
"""
