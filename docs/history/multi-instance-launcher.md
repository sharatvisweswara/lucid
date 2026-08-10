# Multi-instance launcher

## Status

Superseded. The current Docker stack, Tauri shell, and backend/frontend split
made this proposed launcher unnecessary as a near-term roadmap item. Retained
for context if multi-instance developer workflows become a demonstrated need.

## Problem

Today a developer can't run a "dev" instance and a "prod" instance side-by-side
on the same Mac. Port 19432 is hardcoded in `docker-compose.yml` and port 8000
is hardcoded in `hermione-api`. Running two instances means a manual port dance,
and `task db:reset` unconditionally runs `docker compose down -v`, which would
wipe whichever instance it touches. There's no namespacing and no safety guard.

This plan specifies a `hermione up [--instance NAME]` launcher that gives each
named instance its own data root, its own ports, and its own Docker volume, so
the instances are fully isolated and a reset of one can never touch the other.

## Settled decisions

### 1. Audience: developers/collaborators only

The launcher targets people who can run Docker or `uv`. Non-technical end users
who want a zero-install app (Tauri bundle, `.dmg`, etc.) are deferred. The
launcher is designed so a Tauri shell could later just invoke it as a child
process — the instance boundary and port model don't need to change for that.

### 2. Keep Postgres + pgvector + procrastinate

The worker queue is procrastinate, which is Postgres-only. Switching to an
embedded store would require rewriting the queue layer, not just swapping the
vector index. That cost is unjustifiable for a developer-only audience that can
already run Docker.

For completeness, a comparison of the three credible options:

| | Postgres + pgvector | SQLite + sqlite-vec | DuckDB |
|---|---|---|---|
| Server to run | Docker (one container) | None | None |
| Vector search maturity | Production-grade, pgvector is stable | Young; sqlite-vec is pre-1.0 | Experimental VSS extension |
| Full-text search | `tsvector` + GIN, well tested | FTS5, adequate | Adequate |
| Concurrent write model | MVCC, multiple writers | WAL with one writer at a time | Single-writer |
| Task-queue coupling | Procrastinate runs natively | No Postgres-backed queue; full rewrite required | Same problem as SQLite |

sqlite-vec becomes worth revisiting only if Hermione later commits to a
zero-dependency desktop app for non-technical users — and even then the
procrastinate rewrite has to be budgeted explicitly.

### 3. Ollama: detect and guide, don't bundle

The launcher runs a preflight check against the local Ollama daemon and the two
required models. If either is missing it prints install/pull instructions and
exits. It does not bundle or manage an inference runtime.

## Design: `hermione up [--instance NAME]`

`NAME` defaults to `"default"`. The following steps happen in order.

### Step 1 — Resolve the per-instance data root

On macOS: `~/Library/Application Support/Hermione/<instance>/`  
On Linux: `$XDG_DATA_HOME/hermione/<instance>/` (falls back to `~/.local/share/hermione/<instance>/`)

The directory is created if it doesn't exist. All per-instance state (the
generated `.env`, the Alembic lock file if one is ever used, any local log
files) lives here. Nothing is written to the project root.

### Step 2 — Dynamic port allocation

For each required port (API, Postgres host port) the launcher opens a socket
bound to `127.0.0.1:0`, reads back the OS-assigned port with `getsockname()`,
then closes the socket before passing the port to the child process. This
guarantees an available port at the moment of assignment.

There's a small TOCTOU window between closing the socket and the child binding
it, but in practice this is fine on a developer machine where no adversary is
racing for ports. The alternative — keeping the socket open and passing the fd —
is too invasive for how uvicorn and Docker receive port config.

MCP uses stdio transport and needs no port. Vite (dev UI) also gets a
dynamically allocated port in dev mode.

### Step 3 — Scoped Postgres via Docker Compose

The launcher sets `COMPOSE_PROJECT_NAME=hermione-<instance>` and passes the
allocated host port as an environment variable before calling `docker compose
up -d`. Example:

```
COMPOSE_PROJECT_NAME=hermione-dev \
HERMIONE_DB_PORT=54321 \
docker compose up -d
```

With `COMPOSE_PROJECT_NAME` set, Docker Compose names all resources with that
prefix (`hermione-dev-db-1`, volume `hermione-dev_hermione-pgdata`, etc.). Each
instance therefore owns a separate named volume. Running `docker compose down -v`
within one project can only ever destroy that project's volume — cross-instance
data destruction is impossible by construction.

This is the core isolation property: a `hermione reset --instance dev` never
touches the `prod` volume, because `prod`'s volume is not part of the `dev`
compose project.

Note: `docker-compose.yml` currently hardcodes the host port as `"19432:5432"`.
This needs to change to `"${HERMIONE_DB_PORT:-19432}:5432"` before the launcher
can work. See Required code changes.

### Step 4 — Migrations, then start processes

After Postgres is up and accepting connections the launcher runs:

```
uv run alembic upgrade head
```

with `DATABASE_URL` pointing at the dynamically chosen port. Then it starts
uvicorn (API) and the procrastinate worker as subprocesses, both bound to
`127.0.0.1` and both receiving their runtime config via environment variables
written to the per-instance data root and exported into the subprocess
environment.

### Step 5 — Ollama preflight

Before starting any process the launcher does:

```
GET http://127.0.0.1:11434/api/tags
```

If the request fails (Ollama not running), it prints:

```
Ollama is not running. Install: https://ollama.com
Then run: ollama serve
```

If the response succeeds, the launcher checks that both required models are
present — `nomic-embed-text` (embedding) and `gemma3:4b` (LLM), matching the
defaults in `config.py`. If either is missing:

```
Missing model: nomic-embed-text
Pull it with: ollama pull nomic-embed-text
```

The launcher aborts if any preflight check fails.

### Step 6 — Handing the API URL to the web UI

The API port is dynamic, so the UI can't bake it in at build time. Two paths:

**Dev mode (Vite running separately).** The launcher writes the API URL to
`web/.env.local` (e.g. `VITE_API_BASE_URL=http://127.0.0.1:<port>`). Vite picks
up `.env.local` automatically on next start. The proxy target in `vite.config.ts`
currently hardcodes `http://127.0.0.1:8000`; this also needs to read from the
env var so the proxy forwards to the right port. In dev mode CORS must allow the
Vite origin, so `app.py` needs to accept a configurable CORS origin list rather
than the hardcoded `_DEV_ORIGINS` pointing at port 5173.

**Non-dev (packaged) mode.** Have FastAPI serve the built `web/dist/` as static
files mounted at `/`. The UI is then same-origin with the API, no CORS config is
needed, and the port is irrelevant to the UI — it just calls `/api/...` relative
to its own origin. This removes `_DEV_ORIGINS` from the concern entirely for
deployed usage and is the recommended path for distributing Hermione to
collaborators. `app.py` would gain an optional `StaticFiles` mount that activates
when `web/dist/` is present.

### Step 7 — Teardown

`Ctrl-C` sends SIGINT to the launcher. The launcher catches it, terminates its
child processes (uvicorn, worker), and stops the compose project with
`docker compose stop` (no `-v`). Volumes are never touched on normal shutdown.

A separate command — `hermione reset --instance NAME` — is the only action that
runs `docker compose down -v` and wipes the volume. It requires explicit
confirmation and only ever affects the named instance.

## Per-instance isolation recap

Each instance gets:
- Its own data root under the OS app-data path
- Its own `COMPOSE_PROJECT_NAME`, meaning its own Docker network and named volume
- Its own dynamically allocated host port for Postgres
- Its own API port

A dev DB reset (`hermione reset --instance dev`) only calls `docker compose
down -v` with `COMPOSE_PROJECT_NAME=hermione-dev`. The prod volume lives in
`COMPOSE_PROJECT_NAME=hermione-prod` and is untouched.

## Required code changes

- **`docker-compose.yml`**: Change the `ports` mapping from `"19432:5432"` to
  `"${HERMIONE_DB_PORT:-19432}:5432"` so the host port is parameterizable.
- **`config.py`**: Support loading a per-instance `.env` file (e.g. by accepting
  `HERMIONE_ENV_FILE` as an env var that `pydantic-settings` reads before the
  default `.env`). This lets the launcher write a per-instance `.env` under the
  data root and point `config.py` at it without touching the project-level `.env`.
- **`api/app.py`**: Read allowed CORS origins from config/env rather than the
  hardcoded `_DEV_ORIGINS` list. In non-dev mode, mount `web/dist/` as
  `StaticFiles` at `/` and drop the CORS middleware entirely.
- **`web/vite.config.ts`**: Read the proxy target from `VITE_API_BASE_URL` so the
  dev proxy points at the correct dynamic port.
- **New launcher entry point**: Add `hermione up` and `hermione reset` subcommands
  to the existing Typer CLI at `hermione.cli.app`. Register a `hermione-up`
  script in `pyproject.toml` or hang it off the existing `hermione` command.
- **Taskfile tasks**: Add `up`, `up:dev`, and `reset` tasks that wrap the new
  launcher, plus update `db:up`, `db:down`, and `db:reset` to accept an
  `--instance` flag (or note they continue to operate on the default instance).

## Deferred / future

**Tauri native bundle for non-technical users.** A `.dmg` that requires no
Docker or `uv` would need: embedded Postgres (via a Rust crate such as
`pg-embed` or a vendored binary), pgvector compiled in, a PyInstaller-frozen
Python sidecar for the Hermione process, and macOS codesigning/notarization. The
Python and Postgres packaging alone is weeks of work, and the sqlite-vec option
(replacing Postgres entirely) doesn't escape that unless the procrastinate
dependency is also replaced. This is explicitly out of scope here. When the
project is ready to pursue it, a separate plan should address: whether to replace
procrastinate with an embedded queue (e.g. using SQLite + a custom worker loop),
whether to use sqlite-vec for vector search, and the full packaging and
distribution pipeline.

**sqlite-vec as an embedded store.** Worth considering only in the context of the
Tauri bundle above, where eliminating Docker is the point. Adopting it in the
current developer-facing setup buys nothing and costs the procrastinate rewrite.
