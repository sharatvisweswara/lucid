# Server diagnostics and readiness

Use the API's component report to distinguish a reachable server from a usable
processing stack. Run the existing CLI against an explicit origin or the saved
`lucid endpoint set` origin:

```sh
lucid endpoint diagnostics http://127.0.0.1:8000
lucid endpoint diagnostics
curl --max-time 6 http://127.0.0.1:8000/api/health/ready
```

The CLI prints JSON, preserves component details on HTTP 503, and exits 0 when
required components are ready or 1 otherwise. It needs HTTP access only, not
database credentials. A server predating these endpoints produces an actionable
diagnostic failure. It does not change the saved origin.

## Endpoint contract

| Endpoint | Meaning | Dependencies and status |
|---|---|---|
| `GET /api/bootstrap` | Product/API compatibility for clients | Existing contract, independent of readiness |
| `GET /api/health/live` | API process can answer requests | No DB, models, queue, or source calls; 200 `{"status":"alive"}` |
| `GET /api/health/ready` | Component readiness and operator diagnostics | 200 when required components are available, otherwise 503 with the same report shape |

Readiness never gates library routes or bootstrap. `library_available` means the
database is reachable and its relational schema matches this server, even if
worker/model readiness is failing. It is a diagnostic indication, not an
authorization check or a guarantee that every library query will succeed.

The report includes `ready`, `status`, `library_available`, `checked_at`,
`cache_seconds`, `probe_timeout_seconds`, and `components`. Each component has a
`status`, stable `code`, and safe recovery `message`; worker, queue and sources
also include aggregate metrics. Required components are `database`, `schema`,
`queue`, `worker`, `embedding`, `generation`, and `chat`. The separate
`interactive_chat_worker` component, `sources` and the disabled optional
`decision_model` do not affect overall readiness. Check the interactive worker
component even when the overall response is successful.

Queue lag or orphaned running work produces a `warning` while a fresh worker
can still serve new work. Warnings do not fail overall readiness. A missing or
stale worker, unavailable queue/schema, or missing required model does fail it.
Inspect warnings even when the HTTP status is 200.

## Checks and recovery

| Component / code | Check | Operator action |
|---|---|---|
| `database_unavailable` | Dedicated, bounded Postgres connection and `SELECT 1` | Check `DATABASE_URL`, credentials, network and Postgres logs; do not reset data |
| `schema_unavailable` / `schema_mismatch` | Alembic revisions match this release's migration bundle; documents and pgvector are available | Run the matching release's `lucid-migrate` (Compose: `docker compose run --rm migrate`); inspect migration failures before restarting services |
| `queue_unavailable` | Procrastinate heartbeat/defer/fetch functions and queue tables are queryable | Inspect migration logs and installed Procrastinate schema; `lucid-migrate` installs a fresh queue but does not repair a partial/existing queue schema automatically |
| `worker_missing_or_stale` | At least one native Procrastinate durable heartbeat is fresh | Start/restart `lucid-worker` (Compose: `docker compose up -d worker`); check worker DB access and logs |
| `interactive_chat_worker` / `worker_missing_or_stale` | Dedicated interactive worker registration and fresh native heartbeat | Start/restart it with `docker compose up -d interactive-chat` or `task worker:chat` for host development; inspect its logs and database access |
| `queue_delayed` (warning) | Due job count, oldest due age, running jobs and jobs with absent/stale owning workers | Inspect backlog, model/parser throughput, worker logs and stalled jobs; assess interrupted jobs before retrying side effects |
| `model_configuration_invalid` | Selected model URL, key and name are structurally valid | Correct that component's `BASE_URL`, `API_KEY`, and `MODEL`; restart API/worker to load configuration |
| `model_endpoint_unavailable` | Bounded authenticated `GET /models` succeeds with a valid catalog | Check the selected server, routing, credentials, catalog response size and API compatibility |
| `model_missing` | Configured model ID is advertised (Ollama's implicit `:latest` is accepted) | Install the configured model on its server or correct the name; diagnostics never download or fall back |
| `source_failures` (warning) | Aggregate persisted failure counts for enabled streams | Inspect the affected stream through existing stream/feed APIs or CLI; repair connector credentials or source access |

`blocked` means an upstream dependency prevented a check, rather than proving a
second independent failure. Disabled sources are excluded from failure counts.
No RSS/IMAP/Slack/GitHub/Jira request is made during health checks; source status
reflects previous polls, not a live connectivity test. This runtime has no
configured decision-model service, so its component is explicitly disabled.
An unused OpenRouter configuration is never probed. An explicitly selected
OpenRouter endpoint is treated like any other configured required provider.

## Bounds, heartbeat, and busy operation

Database work has a two-second overall deadline, two-second connect timeout,
1.5-second statement timeout, and 0.5-second lock timeout. Diagnostics use a
dedicated read-only, autocommit connection rather than waiting for a slot in the
application's pool. They do not retain a database transaction across model or
other network calls. Queue pool connections open lazily, allowing API
liveness/diagnostics to start even if Postgres is unavailable. The supported
Compose startup still requires the ordered migration service to succeed.

The embedding, generation, and chat probes run concurrently with two-second
overall deadlines per unique endpoint/key. Shared catalogs are requested once;
responses are capped at 8 MiB. Only `GET /models` is used: no inference,
embedding, download, fallback or optional source requests. Catalog success does
not prove inference quality, embedding dimensions, free memory, or model load
latency. Redirects and environment proxies are disabled. Messages omit endpoint
values, credentials, provider bodies, job arguments and document/source content.

One in-flight report is shared by concurrent callers in each API process;
results are cached for five seconds after completion. A caller disconnect does
not cancel another caller's probes. `checked_at` identifies the sample time.
HTTP responses set `Cache-Control: no-store` so intermediary caches do not add
another freshness window. Poll at most every five seconds and allow six seconds
for the complete HTTP request; scheduling and network overhead are additional
to the probe deadlines.

Procrastinate 3.8.1 already owns the durable
`procrastinate_workers.last_heartbeat` signal, registered before consuming jobs,
updated on its worker event loop independently of occupied job slots, and
removed on graceful shutdown. No second heartbeat model/migration is needed.
After a crash, its persisted timestamp becomes stale; a restarted worker
prunes stale registrations and registers itself. This does not promise
automatic retry of every interrupted job.

| Environment setting | Default | Meaning |
|---|---|---|
| `WORKER_HEARTBEAT_SECONDS` | 10 | Native worker pulse interval, 1–60 seconds |
| `WORKER_STALE_SECONDS` | 60 | Freshness/pruning window, 3–600 seconds and at least three pulse intervals |
| `QUEUE_LAG_WARNING_SECONDS` | 300 | Warning threshold for oldest due job, minimum 1 second |

API and worker must use the same timing configuration. Abrupt-stop detection
can take the stale window plus five seconds of report caching; graceful stops
usually show sooner. Long async jobs keep pulsing. Synchronous parser code that
blocks the worker event loop also blocks its real heartbeat and is correctly
reported stale; there is no independent pulse to mask a stuck consumer. The
separate API process remains able to report that state. Liveness is not a
guarantee against API CPU starvation or exhausted host/Postgres resources.

## Logs and safe sharing

```sh
docker compose logs --tail=100 api worker migrate postgres
task backend:logs -- worker
```

The Python API, worker and migration entrypoints write to stdout/stderr; direct
host runs appear in their launching terminal. Stock Compose uses Docker's
configured logging driver and has no separate Lucid log-file directory.
Inspect model-server logs on the configured model host. `LUCID_LOG_LEVEL`
controls backend Python verbosity.

The readiness JSON is designed for safe sharing. Ordinary application logs can
contain source titles, task arguments, provider errors or content: review and
redact excerpts before sharing. Avoid pasting `.env`, `docker compose config`,
`docker inspect`, raw database job rows, or secrets-store output into reports.

## D2 verification evidence (2026-11-14)

Verified from the D0/D1 baseline `6a958cb` on macOS arm64 using Python 3.13.11,
Procrastinate 3.8.1, and the existing disposable pgvector/Postgres service at
`127.0.0.1:19432`. Every reset and smoke mutation targeted the dedicated
`lucid_d2_test` database; no production or shared E2E database was reset.
Postgres reported `17.12 (Debian 17.12-1.pgdg12+1)`; the disposable DB image
was `docker.io/pgvector/pgvector:pg17`, local image ID
`sha256:ea96e1a928194d1e68177f53a4d05cf972ce6bbf2eeff6d7e94b447b95c6395c`.
Model catalogs were local HTTP doubles, with no public service or paid call.
Final backend verification passed **542 tests with 2 opt-in Ollama skips** in
15.76 seconds; full backend/test Ruff checks and `git diff --check` passed.

```sh
PYTHONPATH=src TEST_DATABASE_URL=postgresql+psycopg://lucid:lucid@127.0.0.1:19432/lucid_d2_test \
  /Users/sharat/Projects/lucid/.venv/bin/python -m pytest -q
/Users/sharat/Projects/lucid/.venv/bin/ruff check src/ tests/
```

For the disposable smoke, subprocesses ran `python -m lucid.api.app`,
`python -m lucid.migrate` twice, the real `lucid.workers.run.main`, and
`python -m lucid.cli.app endpoint diagnostics <local-origin>` with
`PYTHONPATH=src`, an absent env-file path, the dedicated database, local model
double endpoints, and heartbeat/stale windows of 1/3 seconds. An additional
registered async fixture job slept for eight seconds on the real worker's
single default slot; its persisted heartbeat advanced while the slot was busy.

| Scenario | Observed result |
|---|---|
| Empty database, API before migration | Liveness/bootstrap 200; readiness 503 `schema_unavailable` (0.037 s) |
| First migration and repeated migration | Both exit 0; relational head `e8f2b3c4d5e6`, native heartbeat table installed |
| Worker stopped | Readiness 503 `worker_missing_or_stale` (0.048 s) |
| Real worker, its only job slot occupied | Persisted heartbeat advanced; readiness 200 (0.060 s), library 200 |
| Graceful worker stop | Native heartbeat row removed |
| Worker killed, heartbeat older than three seconds | Readiness 503 `worker_missing_or_stale` (0.061 s) |
| Worker restart after stale registration | Readiness 200 `heartbeat_fresh` (0.060 s); remote CLI exit 0 |
| Embedding model removed from local catalog | Readiness 503 `model_missing` (0.062 s), library/bootstrap 200, CLI exit 1 with component details |
| Local model endpoint returns 503/private body | Readiness 503 `model_endpoint_unavailable` (0.058 s), provider body absent from report |
| Database configured to a closed local port | API starts; liveness/bootstrap 200, readiness 503 `database_unavailable` (0.030 s), credentials absent from report |

Focused automated checks also cover malformed URLs/catalogs, failed model
authentication, redirects, response-size limits, concurrent deadlines,
single-flight/disconnect caching, stale/missing/schema/queue states, future
scheduled jobs, unscheduled-job lag, orphaned work, disabled/failing sources,
and safe errors through the actual deployment configuration entrypoint, plus
readiness with the only application database pool slot occupied. This is
source-level D2 acceptance, not a Linux release-image, cross-architecture,
actual inference, authenticated remote deployment, or synchronous-parser
throughput claim.
