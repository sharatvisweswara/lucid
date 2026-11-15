# Source connection setup verification — 2026-11-15

Implementation baseline: `7d121fe` on local `main`, including the approved
`docs/plans/source-connection-startup.md`. This dispatch authored the changes
directly in `/Users/sharat/Projects/hermione`, without helper agents. Nothing was
pushed or published; no app GitHub resources, personal/work sources, live
providers, models, walkthrough containers, operator configuration or installed
Hermione application were changed or consumed.

## Implementation provenance

- `streams/setup.py`: bounded read-only email/RSS/GitHub/Jira validation outside
  DB transactions, followed by atomic source/secret/native-job persistence.
- `streams/queue.py`: shared queueing-lock deferral, native status reads, and
  completeness guards. Uses the existing locked Procrastinate 3.8.1 external
  connection support on SQLAlchemy's psycopg driver connection; no queue or
  dependency migration. Real Postgres tests exercise its actual stored procedure
  and duplicate savepoint handling, not just a deferrer mock.
- `streams/service.py`: optional caller-owned transaction for bare persistence;
  existing internal callers keep network-free behavior. HTTP setup endpoints,
  API-backed CLI source setup, and MCP RSS use the orchestrated path.
- IMAP: verified TLS remains the existing default; setup uses the existing
  mailbox wire encoder plus `EXAMINE`. Failed/cancelled authentication and all
  validation exits close transport and cancel/await connection/greeting tasks.
- Slack: OAuth persists disabled in one transaction; selected-channel activation
  and its initial native job commit together. No expansion of its release gate.
- Command Center, typed data seam and Settings: pending validation, guarded
  submission, correction/retry, secret-free queued/running/completed/failed
  progress and source/inbox/Library refresh. Request validation no longer echoes
  rejected input values, including credentials.

## Automated checks

All commands below ran from the repo root unless a `cd web` is shown. No shared
database was reset: every backend invocation explicitly selected
`127.0.0.1:19432/hermione_source_connection_test`.

```sh
TEST_DATABASE_URL=postgresql+psycopg://hermione:hermione@127.0.0.1:19432/hermione_source_connection_test .venv/bin/pytest tests/test_source_setup.py tests/test_api.py tests/test_stream_workers.py tests/test_feed_mcp.py tests/test_stream_service.py tests/test_selective_email_e2e.py tests/test_selective_email_polling.py tests/test_imap_acquire.py tests/test_slack_adapter.py tests/test_feed_cli.py tests/test_mailbox_cli.py tests/test_cli_secrets.py tests/test_api_client.py -q --disable-warnings --maxfail=2
```

Result: **199 passed**, exit 0, 8.73 seconds. Includes provider credential/mailbox,
unreachable/TLS/timeout failure, secret-safe errors and rollback, concurrent
create races, native queue deduplication, enqueue failure/retry, disabled and
incomplete sources, actual native-worker dispatch, Slack activation rollback,
HTTP stream cleanup and redirect guard tests.

After the final greeting-task cleanup improvement:

```sh
TEST_DATABASE_URL=postgresql+psycopg://hermione:hermione@127.0.0.1:19432/hermione_source_connection_test .venv/bin/pytest tests/test_source_setup.py tests/test_imap_acquire.py tests/test_selective_email_e2e.py tests/test_stream_workers.py -q --disable-warnings
```

Result: **88 passed**, exit 0, 3.09 seconds. This adds assertions that IMAP
protocol greeting tasks are cancelled on failure/timeout/cancellation as well
as the socket task and transport. The test teardown removed the browser fixture
from the dedicated database after its API was stopped.

```sh
.venv/bin/ruff check src/hermione/streams src/hermione/ingest/streams/{imap,slack}.py src/hermione/workers/streams.py src/hermione/api/{errors,schemas,routers/streams}.py src/hermione/mcp/server.py tests/{conftest,test_api,test_feed_mcp,test_stream_workers,test_source_setup}.py scripts/source_connection/fixture.py
.venv/bin/ruff format --check src/hermione/streams src/hermione/ingest/streams/{imap,slack}.py src/hermione/workers/streams.py src/hermione/api/{errors,schemas,routers/streams}.py src/hermione/mcp/server.py tests/{conftest,test_api,test_feed_mcp,test_stream_workers,test_source_setup}.py scripts/source_connection/fixture.py
git diff --check
cd web
npm test -- --reporter=dot
npx tsc -p tsconfig.app.json --noEmit
npm run lint
```

Results: Ruff checks and formatting, diff whitespace and TypeScript passed;
**43 frontend files / 201 tests passed**, exit 0, 21.08 seconds. Frontend lint
exited 0 with the two existing warnings in `VirtualList.tsx` and
`QuarantinePage.tsx`; no new errors/warnings.

## Standalone Orca browser check

Used the committed `scripts/source_connection/fixture.py` and the exact commands
in `docs/guides/source-setup.md`: dedicated API `127.0.0.1:8018`, Vite
`127.0.0.1:5178`. The native queue/worker, selective-email poller and Postgres
ledger execute; provider I/O and expensive document indexing use the established
stateful selective-email test doubles. The existing `task e2e` guard and shared
`hermione_e2e` database were not touched.

Orca executable: `/Applications/Orca.app/Contents/Resources/bin/orca`.
Browser page: `2b6ed0b2-014c-4f9d-a6e3-b21a2beb7afa`. Representative commands:

```sh
/Applications/Orca.app/Contents/Resources/bin/orca tab create --url http://127.0.0.1:5178 --json
/Applications/Orca.app/Contents/Resources/bin/orca wait --page 2b6ed0b2-014c-4f9d-a6e3-b21a2beb7afa --text 'Authentication failed' --json
/Applications/Orca.app/Contents/Resources/bin/orca wait --page 2b6ed0b2-014c-4f9d-a6e3-b21a2beb7afa --text 'Sync queued' --json
curl -fsS -X POST http://127.0.0.1:8018/fixture/start-sync
/Applications/Orca.app/Contents/Resources/bin/orca wait --page 2b6ed0b2-014c-4f9d-a6e3-b21a2beb7afa --text 'Sync running' --json
/Applications/Orca.app/Contents/Resources/bin/orca wait --page 2b6ed0b2-014c-4f9d-a6e3-b21a2beb7afa --text 'Sync completed' --json
curl -fsS http://127.0.0.1:8018/fixture/evidence
```

Observed: visible validation status and disabled submit; safe failed-auth alert
with correction fields retained; correction/retry leading to queued, running,
completed; one `selective 2` document in Library. Focus remained empty because
email capture mode is intentionally preserved. Fixture evidence:

```json
{"body_fetches":1,"indexed_count":1,"validation_connections_closed":true}
```

The unflagged message's body was never fetched. Screenshots were visually
inspected; the progress line was moved above the connector tiles so it remains
visible after success. Files retained locally (git-ignored):

- `.e2e-artifacts/source-connection-2026-11-15/validation-retry.png`
- `.e2e-artifacts/source-connection-2026-11-15/sync-queued.png`
- `.e2e-artifacts/source-connection-2026-11-15/sync-running.png`
- `.e2e-artifacts/source-connection-2026-11-15/sync-completed.png`
- `.e2e-artifacts/source-connection-2026-11-15/library-captured.png`
- `.e2e-artifacts/source-connection-2026-11-15/evidence.json`

Closed only this browser tab and stopped only this fixture API/Vite process
(PIDs 80413 and 80506). No fixture services remain listening on 8018/5178.

## Remaining acceptance

Live-provider checks were deliberately not run. Keep the source-setup plan
active for explicitly authorized disposable IMAP/TLS/mailbox and RSS/GitHub/Jira
provider acceptance, and retain Slack's existing workspace/privacy/capacity gate.
The coordinator reviews the local commit before rebuilding walkthrough artifacts.

## Review follow-up: retained queue history

Fixed a status-history bug found after the implementation review: an old retained
failed job could keep a source failed even after a later successful poll cleared
its error. The grouped native status query now includes successful terminal
events, compares failure/success event times with persisted `last_success_at`,
and gives running then queued jobs priority over terminal history. Execution
times, rather than job IDs, determine the latest terminal outcome. Persisted
source errors still report failure even if a connector catches its provider
error and its native task returns successfully.

The same query reads the current persisted source outcome alongside job history.
This also covers successful-job/event cleanup and the race where a worker
finishes between the HTTP handler's source listing and its queue-status query.
No UI, schema, dependency, provider or runtime changes were needed.

Focused validation (dedicated database only; the coordinator's concurrent
`hermione_source_combined_test` run was not touched):

```sh
TEST_DATABASE_URL=postgresql+psycopg://hermione:hermione@127.0.0.1:19432/hermione_source_connection_test .venv/bin/pytest tests/test_source_setup.py -q --disable-warnings --maxfail=1
.venv/bin/ruff check src/hermione/streams/queue.py tests/test_source_setup.py
.venv/bin/ruff format --check src/hermione/streams/queue.py tests/test_source_setup.py
git diff --check
```

Result: **44 passed**, exit 0, 2.54 seconds; Ruff/format and whitespace checks
passed. Eleven new mixed-history cases use real native deferral and status-event
triggers: failed → successful same-job retry/new poll with success retained or
deleted, retained native success without a source timestamp, old failure plus
queued/running work (including a later queued follow-up), new failure after old
success with success retained/deleted, execution order differing from job-ID
order, and successful cleanup after a stale source-listing snapshot. No full
suite, browser rerun, provider call, rebuild or push was performed for this fix.

## Coordinator review and build verification

The coordinator reviewed `e4e9be3` and requested the retained-history correction
in `4e33d0a`, then independently verified the assembled source. Final command:

```sh
env -u DATABASE_URL TEST_DATABASE_URL=postgresql+psycopg://hermione:hermione@127.0.0.1:19432/hermione_source_combined_test uv run pytest -q
uv run ruff check src tests scripts
git diff --check
```

Result: **752 passed, 2 opt-in skips in 34.71 seconds**; Ruff and whitespace
checks passed. The earlier full run before the review correction passed 741
tests. The worker's 201 frontend tests and browser verification above remain
applicable; the review correction changed no frontend files.

Current native macOS Tauri production build passed and was staged with its
Hermione icon and verified local signature. Full frozen Linux/arm64 backend and
nginx web builds passed using the existing bounded M4 builder and source revision
`4e33d0a1fda7706c1c0ca9a8ad1f5d772e6c02f2`:

- Local backend image `hermione-walkthrough-backend:4e33d0a`:
  `sha256:572967e288ecfcdf7313a78148b703041403ab2ac33585ea94e61081aa6a01e3`.
- Local web image `hermione-walkthrough-web:4e33d0a`:
  `sha256:07a343c5026edf61aa8f18771f8f5e2e390aff6dd51a5a1ce1ea04acd61e0081`.

The backend passed network-disabled operator configuration checks and exact
source-hash/import checks for setup, queue, source router and polling worker.
The web image passed HTML and SPA-route HTTP checks on a unique dynamic loopback
port, and its temporary container was removed. The builder was stopped after
completion, retaining its cache. These are local images, not GHCR publication
or live-provider acceptance. Installed walkthrough processes were left intact
while preparing the update.

Orca rejected the follow-up worker's completion bookkeeping with
`worker_identity_changed`. This was not a code/test failure. After independently
checking the commit and full suite, the coordinator used the exact guarded
worker-stop (`ctx_ce90ae800c1f`, confirmed `stopped`/`closed_agent_terminal`),
manually reconciled Task `task_03509f62589e` as completed, and released the
worker resource. No accepted worker_done provenance is claimed for that
follow-up, and the identity guard was not bypassed.

After explicit user approval, the coordinator installed the staged native app
and selected the verified backend/web image IDs above. The standard ordered
migration/start path exited zero. API readiness, live worker, bootstrap, source
listing with `sync_status`, browser HTTP, exact running API/worker/web images,
native app relaunch and local signature checks passed. The private operator
file's checksum was unchanged; existing database/parser-cache volumes were
retained. No provider connection was created or manually polled during this
upgrade. Local installation receipts are retained with the private walkthrough
configuration, and the previous app/image selection remains available for rollback.
