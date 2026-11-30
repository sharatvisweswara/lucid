# Activity stream

Activity records new source polls and document processing in Postgres. It starts
with the Activity migration; there is no historical backfill. Query/chat requests
are outside this journal's scope and retain their existing conversation/session
history.

Each event is an immutable observation, not a mutable job row. A lifecycle has a
stable `run_id`; document runs inherit the parent poll identifier internally and
can be followed alongside its events. Source/document UUIDs remain useful after
those objects are deleted. Native worker runs use `job:<positive bigint>`;
inline and child runs use UUIDs. Event IDs are strings in HTTP JSON.

## Reading activity

`GET /api/activity` accepts:

- `limit`: 1–100, default 50.
- `before`: an opaque cursor returned by the previous page.
- `category`: `sync` or `processing`; omit for both.
- `status`: `queued`, `running`, `succeeded`, `failed`, `skipped`, or
  `interrupted`; omit for all.
- `run_id`: a UUID or `job:<positive bigint>`; includes direct child processing
  runs as well as that run's own events.

The response contains `items`, `next_cursor`, `active`, `observed_at`,
`history_started_at`, and `worker_status` (`online`, `offline`, or `unknown`).
`active` is unfiltered current work, capped at 50. History is ordered by descending
ID and uses indexed keyset pagination. Equal timestamps do not change ordering;
new events appear at the head without shifting older pages. Event identifiers
are allocated under a short transaction advisory lock, so an uncommitted insert
cannot later appear behind a cursor already returned to the client.

`history_started_at` is the oldest retained observation, or null while the journal
is empty. It is not evidence that older work was captured. Invalid filters or
cursors return 400/422. Reads have a three-second overall deadline and short
Postgres statement/lock deadlines. Unavailable activity returns a fixed, safe 503
message; caller cancellation propagates to the actual read. A native queue/worker
read failure also returns 503, so unavailable evidence cannot masquerade as idle.

## What outcomes mean

Setup and scheduler polls enter the existing durable Procrastinate queue. Native
queue transitions record queueing and worker start immediately, including setup
transactions; rolling setup back rolls its queued event back too. Legacy pending
or running jobs remain visible in `active` using `native:<job id>` event IDs,
without fabricating journal history or exposing their arguments.

RSS, email, GitHub, Jira, and Slack record poll outcomes, including unchanged,
empty, disabled, already-running, rate-limited, and failed polls. Counts describe
actual observations in that poll, not estimated source totals. For example:

- `discovered` counts returned feed/PR/issue items or claimed Slack threads.
- `captured` counts child captures that finished indexing and queued required
  Understanding. It does not mean analysis is complete. `processed` counts
  child document pipelines observed ready; `failed` records observed failures.
- `unchanged`, `metadata_updated`, `quarantined`, `rejected`, and `item_errors`
  describe the corresponding observed branches.
- Selective email records metadata fetches, new unflagged observations,
  rechecks/reopenings, body fetches, confirmed ready captures, and item errors.
  Bounded backlog counts describe the work selected/returned by that poll, not a
  complete mailbox inventory. Unmeasured pending backlog is omitted.

An adapter returning normally does not establish success. Explicit source outcome
hooks and committed document status determine the result. Transport and item
failures remain failures even if another branch later records source success.
No new captured content is stated plainly when a poll only checks, skips, or
updates metadata. Selective email instrumentation performs no additional message
body fetches or inference. A capture is counted as indexed only after observing
that its document is ready, even if the existing handler swallowed a pipeline
failure.

Document activity covers acquisition, normalization, email cleanup when applicable,
chunking, embedding, references and required Understanding. Capture and analysis
can appear as separate work: a completed capture with Understanding queued is not
a ready document. Required analysis includes classification, applicable extraction,
entity analysis and summary. Partial or failed required analysis leaves the document
failed; inspect its report and retry after fixing the cause. Some capture-stage
cleanup and reference work can still report nonfatal step failures. Activity is
observation, not a substitute for the current document and analysis status.

## Current work and interruptions

Procrastinate remains the only job system. Native job status and the owning
worker's native heartbeat establish queued/running state. A heartbeat for some
other worker cannot prove that this job is alive. Missing/stale owner heartbeat
means interrupted/unknown outcome, never inferred completion. Native cancellations
and deletions without a confirmed application result also produce an interrupted
outcome. Confirmed application results suppress stale native doing snapshots;
newer native retry/start evidence takes precedence over an older terminal event,
even if queue telemetry could not record the retry. Restarting the API does not
erase queue state or journal history.

Inline API/CLI work has no native worker job. Its latest-event projection carries
an expiring liveness lease, renewed in short independent transactions while the
operation is alive. The lease uses the configured worker stale interval (default
60 seconds), renewed at most every heartbeat interval or one third of the stale
interval. Completion stops renewal; cancellation records interruption. A killed
process cannot keep renewing the lease. Expiration means the outcome is unknown,
not proof of success or failure. Lost database access, a blocked event loop, or a
long process pause can also expire evidence; a later observed stage can resume the
run. The UI must present unknown/interrupted work with that qualification.

An indexed `activity_runs` projection points to each run's latest event. Batched
current-work reads use that projection and native state; they do not group the
full journal once per refresh. Reconciliation examines at most 50 abandoned runs
per read, uses short deadlines and row locks, and appends interruption observations.
It does not retry jobs, change documents, or manufacture completion.

## Privacy, failure isolation, and retention

Journal fields are deliberately finite: fixed stage/title/message vocabulary,
identifiers, bounded source/document display titles, nonnegative allowlisted
integer counts, timestamps, and durations. URLs are omitted from display labels.
Raw exceptions, traceback/log text, bodies, configuration, job arguments,
credentials, provider responses, and prompts are never copied into the journal.
Existing diagnostic storage elsewhere is not part of this endpoint.

Application event writes use independent short transactions with a 750 ms overall
budget, a 150 ms lock timeout, and a 350 ms statement timeout. A first write failure
opens a per-run circuit breaker so every subsequent stage does not repeat that
cost. Native queue triggers are fail-open, copy only validated UUID identifiers,
and use bounded lock waits. Journal rows have no source/document foreign keys,
so an event cannot wait on an uncommitted document or extend its transaction
through inference. The latest-event projection is not a scheduler or job queue.

Retention targets 30 days and the most recent 50,000 event IDs, plus latest events
needed by unfinished runs. Each pruning invocation deletes at most 1,000 eligible
rows using indexed age/ID candidates. Pruning runs after application outcomes and
on scheduler ticks, independently of successful work, with a separate 500 ms
cleanup budget after application results. Deleting a latest terminal
event also deletes its projection row through a foreign key. Activity GET does
not prune history. A burst or offline worker can temporarily exceed the target;
subsequent bounded invocations catch up. No documents, sources, native jobs, or
conversation history are deleted by this policy.

## Verification

Activity integration tests use only local deterministic provider doubles and
an explicitly disposable Postgres database. For example:

```sh
env -u DATABASE_URL -u LUCID_OLLAMA_E2E \
  TEST_DATABASE_URL=postgresql+psycopg://lucid:lucid@127.0.0.1:19432/lucid_activity_test \
  LUCID_ENV_FILE=/dev/null .venv/bin/pytest tests/test_activity.py -q
```

The fixture recreates only the named test database. Never point it at a real
library, walkthrough, or end-to-end database. Migration coverage in the Activity
suite uses that same disposable database and verifies fresh/repeated migration,
without historical event insertion.
