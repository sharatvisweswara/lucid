# Connect a source and start syncing

In Command Center, choose a source, enter its settings, and initialize the stream.
The form shows connection validation while the request is pending and prevents
repeated submissions. Successful setup means the source and its first durable
background poll have committed together. The API does not run ingestion or AI
processing in the setup request.

Email validation authenticates over verified IMAP TLS and uses read-only
`EXAMINE` on every watched mailbox. It does not list or download messages.
Mailbox names use the same quoting and modified UTF-7 encoding as the selective
poller. Check the host, port (usually 993), username, provider app password, and
mailbox names when validation fails. Correction fields remain in memory for
retry; credentials are never written to browser storage. Successful setup clears
the credential field, and leaving the connector unmounts its form.

New email streams retain **Starred / Flagged** capture and **capture** mode by
default. Initial sync discovers messages through bounded metadata reads and
fetches bodies only for eligible messages. Captured documents appear in Library;
capture mode does not automatically put them in Focus. Capture all remains an
explicit opt-in.

RSS checks that the URL returns an RSS/Atom feed (including bounded public-host
redirects) and uses its title when none was supplied. GitHub checks token identity
and read access to the repository's pull requests. Jira checks identity, project
access, and the configured JQL with zero requested issue results. Validation has
a 15-second overall deadline, bounded HTTP responses, and verified TLS; raw
provider errors and response bodies are never shown in setup errors.

Slack OAuth creates a disabled source. Selecting one to three approved channels
and explicitly activating snapshots validates channel access, then atomically
activates the source and queues its first snapshot. OAuth alone never queues a
sync. Slack's existing privacy, capacity and real-workspace release checks remain
open in `docs/plans/slack-integration.md`.

## Progress and recovery

Command Center and Settings distinguish queued, running, completed, failed, and
inactive sources. While polls are queued/running, the client refreshes source
status every two seconds and invalidates inbox, Library, and processing queries
as source data changes. A completed poll does not promise that the source had
new eligible content or that captured documents have finished Understanding.
Capture and indexing queue required analysis; a document remains processing until
its current Understanding result is complete. Check document status and Activity
for analysis progress or failure, and retry failed processing after correcting the
cause. See [Document understanding](document-understanding.md).

`source_validation_failed` (HTTP 400) means settings could not be validated;
correct them and submit again. `sync_queue_unavailable` (HTTP 503) means the
initial poll could not be durably queued: the source and encrypted credential
are rolled back, so retry the same form after fixing backend queue availability.
A duplicate source returns `stream_exists` (HTTP 409). A later worker failure is
shown separately; inspect the source in Settings and retry polling after fixing
the problem. Disabled or incomplete sources cannot poll.

All four source creation HTTP endpoints use the same setup service. CLI source
commands use those endpoints; MCP `add_feed` uses the same validation/queue
orchestrator. The lower-level `create_stream` persistence helper deliberately
continues to support fixtures, migrations and other internal callers without
network validation or automatic enqueueing.

The API and periodic scheduler share `enqueue_stream_poll` and the
`poll:<stream-id>` Procrastinate queueing lock. Setup passes the transaction's
existing psycopg connection to the native deferrer, using a savepoint for a
queueing-lock duplicate. Only the source ID enters job arguments. Validation
finishes before any persistence transaction begins. There is no separate queue,
inline first sync, or new database schema/model.

## Deterministic verification

Never use personal credentials or provider endpoints for these checks. The
fixture below refuses any database except
`127.0.0.1:19432/lucid_source_connection_test`. Stop its API before running
pytest again; pytest recreates only the explicitly named test database.

From the repo root:

```sh
TEST_DATABASE_URL=postgresql+psycopg://lucid:lucid@127.0.0.1:19432/lucid_source_connection_test .venv/bin/pytest tests/test_source_setup.py -q
DATABASE_URL=postgresql+psycopg://lucid:lucid@127.0.0.1:19432/lucid_source_connection_test LUCID_ENCRYPTION_KEY=r7gp2N-4eaDeTHgrkh4KvQaM2MQv5c0A6A5jDFR5wJ0= .venv/bin/python scripts/source_connection/fixture.py
DATABASE_URL=postgresql+psycopg://lucid:lucid@127.0.0.1:19432/lucid_source_connection_test LUCID_ENCRYPTION_KEY=r7gp2N-4eaDeTHgrkh4KvQaM2MQv5c0A6A5jDFR5wJ0= CORS_ORIGINS='["http://127.0.0.1:5178"]' .venv/bin/uvicorn scripts.source_connection.fixture:app --host 127.0.0.1 --port 8018
```

The key above is a disposable, published fixture key; never use it for real data.
In another terminal:

```sh
cd web
VITE_DATA_CLIENT=http VITE_DEFAULT_BACKEND_ORIGIN=http://127.0.0.1:8018 npm run dev -- --host 127.0.0.1 --port 5178 --strictPort
```

Open `http://127.0.0.1:5178` in Orca's embedded browser and connect it to the
fixture backend on port 8018. Add an email source with host
`imap.fixture.invalid`, username `fixture@example.invalid`, password `bad`, and
mailbox `INBOX`. Observe pending validation, a sanitized authentication error,
and retained correction fields. Change the password to `fixture-password` and
retry; observe the queued state. No provider is contacted: the process uses the
established stateful IMAP protocol double from the selective-email tests.

The fixture deliberately waits for this command before starting the real native
poll worker, so both queued and running states can be inspected:

```sh
curl -fsS -X POST http://127.0.0.1:8018/fixture/start-sync
curl -fsS http://127.0.0.1:8018/fixture/evidence
```

Observe running then completed sync and `selective 2` in Library. Evidence
should report one indexed item, one body fetch (the flagged message only), and
closed validation connections. The real selective poller and durable worker
execute; only provider I/O and expensive document indexing are doubles. Stop
these two development processes and close their browser tab when done. Re-run
the dedicated backend tests to remove the uniquely isolated fixture data.

Live-provider acceptance remains separate: verified-TLS email/app-password and
mailbox behavior against an explicitly authorized disposable account, real
RSS/GitHub/Jira permissions and provider quirks, and Slack's existing release
matrix have **not** been exercised by these doubles.
