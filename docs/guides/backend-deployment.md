# Backend Deployment (Local Docker)

Lucid's backend is a standalone service: Postgres, the FastAPI API, and the
procrastinate worker. Frontends (web, desktop, CLI) connect to it over HTTP and
never own its lifecycle. This guide covers running that backend locally with
Docker Compose, plus the optional same-machine web client container.

For the broader rationale, see the
[backend/frontend separation plan](../history/backend-frontend-separation.md) and
[ARCHITECTURE.md](../ARCHITECTURE.md).

## What the stack contains

`docker-compose.yml` defines seven services:

| Service | Role |
|---|---|
| `postgres` | Postgres 17 + pgvector. Persists to the `lucid-postgres` named volume. |
| `migrate` | One-shot. Runs Alembic plus the procrastinate queue schema, explicitly before `api`/`worker`. |
| `api` | FastAPI server. Binds `0.0.0.0:8000`, published on loopback host port `8000`. |
| `worker` | procrastinate worker. Shares the same image and environment as `api`. |
| `interactive-chat` | Dedicated worker for interactive Chat. |
| `scheduled-ai` | Dedicated scheduled-job dispatch and execution worker. |
| `web` | Production web bundle served on host port `4173`. It remains a separate browser client and defaults to `http://127.0.0.1:8000` for first-run onboarding. |

`api`, `worker`, `interactive-chat`, `scheduled-ai`, and `migrate` all build from the single root `Dockerfile`. The
`web` service builds from `web/Dockerfile`. The corpus, connector ciphertext, and queue state persist in Postgres.
The encryption key persists in the private operator env file and is shared by API
and worker. Model/parser cache persistence is not yet defined by the stock Compose file.

## First installation and repeat setup

This guide builds from a source checkout. For a source-free bundle, follow the bundled server-release guide. Install Docker with **Compose v2.24.4 or newer**. Python/uv on the
host is optional: provisioning runs the image's existing `lucid secrets
ensure-key` command. Run these commands from the repository root:

```sh
docker compose build api worker interactive-chat scheduled-ai migrate
scripts/docker/setup.sh
# Edit .env: choose reachable model endpoints, installed model names, and CORS origins.
docker compose run --rm --no-deps api /app/.venv/bin/python scripts/docker/check_config.py --models
docker compose up -d postgres api worker interactive-chat scheduled-ai
```

Building and `task db:up` work before `.env` exists. API, worker, and migrations
require a provisioned valid key and structurally valid configuration before
starting. `setup.sh` creates `.env` from `.env.example` if absent, provisions a
key, and restricts the file to owner read/write. It runs as the invoking host
UID/GID so the operator file remains editable on Linux. Repeating setup preserves
both an existing key and other settings. It never starts a database, worker, or
source integration. Do not run setup on every container startup.

For an operator file outside the checkout, use the same exported path for every
Compose/setup command (including after a restart):

```sh
export LUCID_ENV_FILE=/absolute/private/path/lucid.env
scripts/docker/setup.sh
```

Create that file's parent directory first. `LUCID_ENV_FILE` selects the
backend env file; Compose's `--env-file` alone controls interpolation and does
not select the injected operator file. Keep the file private and out of git.
Never paste `docker compose config` or `docker inspect` output into diagnostics:
those commands can expose container environment values.

An existing environment key may seed a new file. If environment and file keys
conflict, or the existing key is malformed, `ensure-key` exits nonzero without
replacing it. Restore the original key for an existing database. Losing it makes
stored connector credentials unreadable; ordinary restart, setup, and image
rebuild never rotate it. Back up the database and operator file together.

### Explicit model servers and downloads

The example selects Ollama for local generation, `nomic-embed-text` embeddings,
and `llama3.2:3b` generation. Pull these models **on the selected model server**
before ingest, and record the installed model IDs/digests with your deployment:

```sh
ollama pull nomic-embed-text
ollama pull llama3.2:3b
ollama list
```

Downloads are operator actions; backend startup and the diagnostic never download
models or silently fall back to a cloud provider. `EMBEDDING_DIMENSIONS=768`
must match the selected embedding model. Model changes can require reindexing;
do not change a populated corpus's embedding model casually.

Set `EMBEDDING_BASE_URL` and `LLM_OLLAMA_BASE_URL` independently, including `/v1`.
The example uses `http://host.docker.internal:11434/v1`; Compose supplies a
`host-gateway` mapping for Linux Docker Engine as well as Docker Desktop.
The model server must listen on an interface reachable by containers, rather
than only its own loopback interface. Alternatively set a private server address,
e.g. `http://192.168.1.10:11434/v1`, for either endpoint. For Python processes
running directly on the model host, use `http://127.0.0.1:11434/v1`.

### Model providers and routing

Set private provider credentials in the backend’s `operator.env`. The three provider
IDs are `ollama`, `openrouter` and `openai`. Ollama uses `LLM_OLLAMA_BASE_URL`,
`LLM_OLLAMA_API_KEY` and `LLM_OLLAMA_MODEL`. OpenRouter uses `LLM_OPENROUTER_API_KEY`
with `https://openrouter.ai/api/v1`. Direct OpenAI uses `LLM_OPENAI_API_KEY` with
`https://api.openai.com/v1`. A hosted key is bound to its provider’s HTTPS endpoint.
Restart the backend services after changing their private environment.

Open **Settings → Models & providers** to select defaults for three kinds of work.
General models serve Chat, Schedules, Ask, titles, summaries, email triage and cleanup. Each configured provider offers three tool-capable tiers. Small prioritizes cost or memory, Medium balances cost and capability, and Large is the most capable choice in that provider’s shortlist. Availability depends on the installed model or the account’s catalog.

| General provider | Small | Medium | Large |
| --- | --- | --- | --- |
| Ollama | `LiquidAI/lfm2.5-350m:q4_0` | `llama3.2:3b` | `qwen3.5:4b` |
| OpenRouter | `anthropic/claude-haiku-5.5` | `anthropic/claude-sonnet-5.5` | `anthropic/claude-opus-5.5` |
| Direct OpenAI | `gpt-5.6-luna` | `gpt-5.6-terra` | `gpt-5.6-sol` |

The General operator default comes from `LLM_PROVIDER` and that provider’s
`LLM_*_MODEL`. Explicit `CHAT_LLM_*` settings can define a separate backend default.
An explicit General choice applies to inheriting general steps. Expand the pipeline overrides
to change a single step. The matching provider's JSON allowlist
(`LLM_OLLAMA_MODELS`, `LLM_OPENROUTER_MODELS`, or `LLM_OPENAI_MODELS`)
can narrow the choices. Existing Chat conversations and run retries keep their
pinned identity. Active schedules and saved settings can show previous models.
Embeddings use their separate `EMBEDDING_*` configuration.

**Decision** controls Understanding classification. Automatic document classification
uses an installed local SystemOne specialist with the configured context window.
The operator’s `UNDERSTANDING_CLASSIFIER_MODEL` and compatible local D3/TEV aliases
appear here. The provider catalogs also advertise dedicated Decisions models,
`openai/gpt-6-luna-decisions` on OpenRouter and `gpt-6-luna` on direct OpenAI.
Automatic library classification keeps its local route. These hosted models use
different native predicate APIs, and their returned probabilities require separate
calibration. [OpenRouter Decisions](https://openrouter.ai/docs/guides/features/decisions) · [OpenAI Decisions](https://developers.openai.com/api/docs/guides/decisions)

An alternative local classifier records its provisional 0.5 threshold on each label.
Only the designated operator classifier can grant financial disclosure clearance.
The financial disclosure screen always uses the operator's native
classifier. The optional shadow email deciders use their separate configuration.

**Extraction** controls Understanding object extraction and **Verified entity
extraction** (the `understanding_entities` pipeline step). Lucid verifies the
native model's template and instructions roles.
The operator’s `UNDERSTANDING_EXTRACTOR_MODEL` and compatible NuExtract3 alias
can serve these steps. If a previous release saved a general model for an extraction
step, Settings retains that old selection and shows the effective local extractor.
Future extraction uses the compatible specialist. Earlier analysis keeps its original
model provenance.

Understanding is required for new documents. Install and configure the local
classifier and extractor, and keep the ordinary worker running: it serves the
dedicated `understanding` queue as well as the other ordinary queues. A capture
remains processing until required analysis completes. For model preparation,
upgrade behavior and retry, see [Document understanding](document-understanding.md).
The former standalone General entity extractor is no longer a pipeline step.
Verified entity extraction recognizes and verifies source-backed mentions for
the graph; Understanding object extraction separately extracts structured objects.
Matching names remain document-local unless they resolve to an explicit alias or
an unambiguous curated identity. Generated same-topic links require two shared
entity IDs; a link is a navigation signal, not proof of a relationship.

Lucid checks stored source evidence and screens typed or pasted text locally before
hosted Chat or scheduled inference. Financial evidence and uncertain inputs require
local processing. The local finance classifier must be available to clear automatic
hosted requests. Classification can miss sensitive content. Choose a local model
when you want all inference for a conversation or schedule to stay on your machine.
Use an Ollama server you control. Lucid checks the selected local alias through
Ollama’s model details before sending content. Cloud-backed aliases and endpoints
that cannot confirm a locally installed model are unsuitable for private inference.
To disable cloud forwarding on the Ollama server itself, set `OLLAMA_NO_CLOUD=1`
for the Ollama process and restart it. [Ollama server configuration](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)

**Settings → Schedules** also requires explicit consent to send eligible material to a
hosted model. [Scheduling guide](scheduled-ai-jobs.md)

### Configuration errors and explicit model verification

Startup checks validate key shape, database URL, endpoint URL shape, required
model names, numeric settings, CORS regex/JSON, and paired optional Slack fields.
They name invalid settings without printing configured values. Model availability
is checked only when explicitly requested:

```sh
# Safe structural check; makes no model/provider calls.
docker compose run --rm --no-deps api /app/.venv/bin/python scripts/docker/check_config.py
# Bounded GET /models checks against exactly the configured servers.
docker compose run --rm --no-deps api /app/.venv/bin/python scripts/docker/check_config.py --models
```

The model check has a five-second HTTP timeout per request, disables automatic
redirects, and exits nonzero for an unreachable endpoint, failed authentication,
invalid model listing, or missing selected model. Errors identify the component
and recovery action without printing response bodies, endpoints, tokens, or key
material. Offline models do not block API/library startup. This is a configuration
check, not comprehensive database/worker readiness or proof of successful model
inference; see the operational limits below.

## Start, stop, inspect

```sh
task backend:build     # build the backend services
task backend:up        # start postgres, migrations, API and workers
task backend:logs      # tail logs (pass a service, e.g. task backend:logs -- api)
task backend:down      # stop the stack (data is preserved)
```

`task backend:up` starts only the backend services. Compose's `depends_on`
ordering starts Postgres, waits for it to be healthy, runs the one-shot
`migrate` service to completion, then starts `api`, `worker`, `interactive-chat`
and `scheduled-ai`. Check each service with `docker compose ps`; the interactive
worker has its own heartbeat-based container health check. Migrations are
an explicit step (the `migrate` service), never hidden inside process startup —
this keeps local behavior predictable and translates cleanly to a later cloud
release flow. The `migrate` step applies the relational schema with Alembic and
then installs procrastinate's task-queue schema, both idempotently.

Interactive turns use the `interactive-chat` queue, separate from the ordinary
worker and scheduled-job execution. The interactive worker runs its own direct
maintenance sweep for overdue or unenqueued turns and interrupted deliveries;
it does not add a periodic reconciliation job to the interactive queue. A turn
whose deadline has passed is failed before inference. If a worker stopped during
a model call, review the interrupted turn and retry it; the request may already
have reached the model.

To run the same-machine browser client inside Compose as well:

```sh
task stack:build
task stack:up
```

That starts the backend plus the `web` service. Open `http://127.0.0.1:4173`.
On first launch the browser client suggests `http://127.0.0.1:8000`, which is
correct for same-machine use because the browser reaches the host-published API
port directly.

Once up, the API is reachable at `http://127.0.0.1:8000`. Verify it:

```sh
curl http://127.0.0.1:8000/api/bootstrap
```

That returns the product name, backend version, and API compatibility version —
the same contract every frontend probes during onboarding.

## Connect a frontend

Point any client at the backend origin (not a full API path):

- Web: launch `task web:dev` and enter `http://127.0.0.1:8000` at onboarding.
- Web in Compose: open `http://127.0.0.1:4173` and keep the suggested default
  backend origin `http://127.0.0.1:8000`.
- Desktop: `task desktop:dev`, same onboarding flow, no sidecar.
- CLI: `lucid endpoint set http://127.0.0.1:8000`.

## Data persistence and reset

Normal shutdown never deletes data. `task backend:down` stops containers but
keeps the `lucid-postgres` volume.

Destroying data is a separate, explicit action:

```sh
task db:reset          # removes the Postgres volume; does not recreate it
```

Only `db:reset` deletes the volume. Nothing else should.

## Back up before entity-curation migrations

Before upgrading a database across the entity merge and alias migration
`c4d5e6f7a8b9`, take a normal Postgres backup. The Alembic schema downgrade is
supported only before aliases or merge results are relied upon. It removes the
alias and curation-audit tables, and it cannot reconstruct the user's original
intent after duplicate mention rows have been flattened into a canonical
entity.

After any real entity merge—or when the upgrade normalized legacy
NFKC/case/whitespace-equivalent duplicates—rollback means restoring the
pre-upgrade backup. Do not use a blind Alembic downgrade as an operational undo;
SHA-28 deliberately has no user-facing merge undo.

## Operator configuration inventory

[`.env.example`](../../.env.example) is the complete operator inventory matching
`Settings` in [`config.py`](../../src/lucid/config.py), including optional
advanced tuning and chat overrides. All listed settings are backend-only.
`migrate`, `api`, and `worker` receive the same file through Compose `env_file`;
web receives no backend environment or connector credentials.

| Settings | Requirement and sensitivity |
|---|---|
| `LUCID_ENCRYPTION_KEY` | Required by backend container startup; sensitive persistent Fernet key. Provision once. |
| `DATABASE_URL` | Required valid Postgres/psycopg URL; sensitive if it contains a password. Compose explicitly overrides the host example with its internal Postgres service URL. |
| `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS` | Required model configuration with defaults in the inventory. Endpoint must be reachable from containers for ingest/query. |
| `EMBEDDING_API_KEY` | Sensitive for authenticated endpoints; `ollama` is a local placeholder. |
| `LLM_PROVIDER`, `LLM_OLLAMA_*`, `LLM_OPENROUTER_*`, `LLM_OPENAI_*` | Each hosted provider needs its own private key to appear in the available catalog. |
| `CHAT_LLM_*`, `CHAT_TURN_*` | Optional chat endpoint/key/model overrides and bounded chat limits. Chat API key is sensitive. |
| `CORS_ORIGINS`, `CORS_ORIGIN_REGEX` | Optional browser allowlist; exact origins use JSON array syntax. Add your client origin for remote browser clients. |
| `LUCID_LOG_LEVEL`, `CHUNK_*` | Optional logging and chunking controls. |
| `STREAM_*`, `IMAP_*` | Optional polling, backfill, limits, and IMAP defaults. Connector credentials are stored through the API, not in these settings. |
| `SLACK_OAUTH_CLIENT_ID`, `SLACK_OAUTH_CLIENT_SECRET`, `SLACK_OAUTH_REDIRECT_URI` | Optional OAuth app configuration. Leave both client fields empty to disable; configure both to enable. Client secret is sensitive; redirect must match the registered callback. |
| Other `SLACK_*` | Optional bounded snapshot/polling controls; current defaults are in the inventory. |

`LUCID_API_HOST` / `LUCID_API_PORT` are process-level bind settings read by
the API entrypoint outside `Settings`; defaults outside Compose are
`127.0.0.1:8000`. Compose overrides the host to `0.0.0.0` inside its container
and publishes port `8000`. `VITE_DEFAULT_BACKEND_ORIGIN` is a separate web build
argument suggesting the initial client endpoint; never put credentials in it.

## Connector support and configuration limits

The API supports dedicated setup endpoints for email, GitHub, Jira, and Slack,
plus generic RSS setup. `GET /api/bootstrap` advertises those five stream kinds.
Generic `POST /api/streams` remains RSS-only; credentialed connectors use their
own endpoints and store ciphertext in the shared `encrypted_secrets` table.
Clients receive stream metadata, not stored plaintext credentials.

API and worker receive the same validated `LUCID_ENCRYPTION_KEY` through the
operator file. Credentialed connector passwords/tokens are encrypted in the
backend `encrypted_secrets` table and are never returned in stream responses or
baked into browser assets.

Slack additionally needs the optional OAuth app settings from the inventory.
See [Slack verification](slack-verification.md) for setup and remaining
real-workspace checks. Configuring OAuth here does not initiate authorization or
contact Slack.

## Disposable deployment acceptance check

After building a local backend image, verify a fresh isolated installation with
synthetic credentials and local HTTP fixtures:

```sh
# Obtain the image tag with: docker compose images api
LUCID_D1_IMAGE=<local-backend-image-tag> scripts/docker/verify-deployment.sh
```

The script creates a unique Compose project and Postgres volume, uses only the
`lucid_d1_test` database, publishes no ports, and removes only its own resources
on exit. It exercises the supported setup path, migrations, API credentialed
connector creation, separate worker decryption and fixture authentication,
repeated setup and restart persistence, malformed/wrong keys, and missing or
unreachable models. The synthetic connector is disabled before starting the
worker; no real source/provider is contacted. Do not substitute a production
Compose project or database for this fixture.

## Operational limits

`/api/bootstrap` is a compatibility handshake, not database/worker/model
readiness. The current API has no application authentication layer, and the
Compose port mappings do not establish a private remote-access boundary.
An authenticated access path, dependency diagnostics, worker health, release
images, and repeatable backup/restore are still deployment work.

## Development port bindings

The source Compose stack publishes Postgres, API and web on 127.0.0.1 by default. Set LUCID_DB_PORT, LUCID_API_PORT or LUCID_WEB_PORT to choose host ports. LUCID_BIND_ADDRESS overrides the bind address explicitly; using a non-loopback address requires a separately configured trusted access boundary. This does not alter an installed server bundle.
