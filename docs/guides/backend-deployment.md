# Backend Deployment (Local Docker)

Hermione's backend is a standalone service: Postgres, the FastAPI API, and the
procrastinate worker. Frontends (web, desktop, CLI) connect to it over HTTP and
never own its lifecycle. This guide covers running that backend locally with
Docker Compose, plus the optional same-machine web client container.

For the broader rationale, see the
[backend/frontend separation plan](../history/backend-frontend-separation.md) and
[ARCHITECTURE.md](../ARCHITECTURE.md).

## What the stack contains

`docker-compose.yml` defines five pieces:

| Service | Role |
|---|---|
| `postgres` | Postgres 17 + pgvector. Persists to the `hermione-postgres` named volume. |
| `migrate` | One-shot. Runs Alembic plus the procrastinate queue schema, explicitly before `api`/`worker`. |
| `api` | FastAPI server. Binds `0.0.0.0:8000`, published on host port `8000`. |
| `worker` | procrastinate worker. Shares the same image and environment as `api`. |
| `web` | Production web bundle served on host port `4173`. It remains a separate browser client and defaults to `http://127.0.0.1:8000` for first-run onboarding. |

`api`, `worker`, and `migrate` all build from the single root `Dockerfile`. The
`web` service builds from `web/Dockerfile`. The corpus, connector ciphertext, and queue state persist in Postgres.
The encryption key must persist separately and be shared by API and worker;
model/parser cache persistence is not yet defined by the stock Compose file.

## Prerequisites

- [Docker](https://www.docker.com/) with Compose v2 (`docker compose`).
- [Ollama](https://ollama.com/) running on the host for embeddings and LLM calls.
  The Compose defaults use `http://host.docker.internal:11434`. Docker Desktop
  supplies that host name; other Docker hosts need an explicit reachable model
  endpoint or host-gateway configuration. The stock file has no `extra_hosts`
  mapping.

Pull the default models on the host before first ingest:

```sh
ollama pull nomic-embed-text
ollama pull llama3.2:3b
```

## Start, stop, inspect

```sh
task backend:build     # build the api/worker/migrate image
task backend:up        # start postgres, run migrations, start api + worker
task backend:logs      # tail logs (pass a service, e.g. task backend:logs -- api)
task backend:down      # stop the stack (data is preserved)
```

`task backend:up` starts only the backend services. Compose's `depends_on`
ordering starts Postgres, waits for it to be healthy, runs the one-shot
`migrate` service to completion, then starts `api` and `worker`. Migrations are
an explicit step (the `migrate` service), never hidden inside process startup —
this keeps local behavior predictable and translates cleanly to a later cloud
release flow. The `migrate` step applies the relational schema with Alembic and
then installs procrastinate's task-queue schema, both idempotently.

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
- CLI: `hermione endpoint set http://127.0.0.1:8000`.

## Data persistence and reset

Normal shutdown never deletes data. `task backend:down` stops containers but
keeps the `hermione-postgres` volume.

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

## Configuration

The compose file sets backend environment inline (see the `&backend-env`
anchor). The settings worth knowing:

| Env var | Purpose | Compose default |
|---|---|---|
| `DATABASE_URL` | Postgres connection string | points at the `postgres` service |
| `HERMIONE_API_HOST` | API bind interface | `0.0.0.0` (reachable outside the container) |
| `HERMIONE_API_PORT` | API listen port | `8000` |
| `CORS_ORIGINS` | JSON array of allowed browser origins | local web + tauri origins |
| `EMBEDDING_BASE_URL` / `LLM_OLLAMA_BASE_URL` | OpenAI-compatible model endpoints | host Ollama |
| `VITE_DEFAULT_BACKEND_ORIGIN` | Suggested first-run backend origin baked into the web build | `http://127.0.0.1:8000` |

To allow a browser client served from another origin, add it to `CORS_ORIGINS`.
The backend does not assume same-origin; a cross-origin browser client is
supported by config alone.

To run the API on a non-default interface or port outside Compose, set
`HERMIONE_API_HOST` / `HERMIONE_API_PORT` and run `hermione-api` directly.

## Connector support and configuration limits

The API supports dedicated setup endpoints for email, GitHub, Jira, and Slack,
plus generic RSS setup. `GET /api/bootstrap` advertises those five stream kinds.
Generic `POST /api/streams` remains RSS-only; credentialed connectors use their
own endpoints and store ciphertext in the shared `encrypted_secrets` table.
Clients receive stream metadata, not stored plaintext credentials.

API and worker must receive the same valid `HERMIONE_ENCRYPTION_KEY` to create
and use encrypted connector credentials. The stock Compose environment does
not yet pass that setting or the Slack OAuth settings. Configure them for both
services through a private deployment override; adding a repeatable secret
provisioning flow remains deployment work. A host `.env` file is not injected
into containers merely by existing beside `docker-compose.yml`.

Slack additionally needs `SLACK_OAUTH_CLIENT_ID`, `SLACK_OAUTH_CLIENT_SECRET`,
and `SLACK_OAUTH_REDIRECT_URI`. See [Slack verification](slack-verification.md)
for setup and the remaining real-workspace checks.

## Operational limits

`/api/bootstrap` is a compatibility handshake, not database/worker/model
readiness. The current API has no application authentication layer, and the
Compose port mappings do not establish a private remote-access boundary.
An authenticated access path, dependency diagnostics, worker health, release
images, and repeatable backup/restore are still deployment work.
