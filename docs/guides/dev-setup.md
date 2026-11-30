# Development Setup

## Prerequisites

- Python 3.13+
- [uv](https://docs.astral.sh/uv/) — package manager
- [Docker](https://www.docker.com/) — local Postgres/backend runtime
- [Ollama](https://ollama.com/) — for local AI models

## Setup

**1. Clone the repo**

```sh
git clone <repo-url>
cd lucid
```

**2. Install dependencies**

```sh
task setup
```

This runs `uv sync`, creates a virtualenv, and installs all dependencies.

**3. Configure environment**

```sh
task backend:build
scripts/docker/setup.sh
```

The setup script creates a private `.env` and provisions one persistent encryption
key shared by API and worker. Repeating setup preserves the key. Edit `.env` to
select reachable model endpoints and installed models before ingest; all current
settings are documented in `.env.example` and
[backend-deployment.md](backend-deployment.md).

For manual non-Docker Python runs, copy `.env.example` to `.env`, run
`uv run lucid secrets ensure-key`, and set `EMBEDDING_BASE_URL` and
`LLM_OLLAMA_BASE_URL` to `http://127.0.0.1:11434/v1` when models run on the same
host. Keep the provisioned file out of git and back it up with the database.

**4. Pull Ollama models**

```sh
ollama pull nomic-embed-text
ollama pull llama3.2:3b
```

`nomic-embed-text` is used for embeddings; `llama3.2:3b` is the default LLM.
Understanding is also required before a document becomes ready. Install the
classifier and extractor and prepare the classifier alias as described in
[Document understanding](document-understanding.md#local-configuration); ensure
the worker can reach those models before ingesting content.

**5. Start the backend**

```sh
task backend:up
```

This starts Docker Postgres, applies migrations, and launches the API plus
background worker as separate backend services. For the full backend stack,
configuration, and data-reset details, see
[backend-deployment.md](backend-deployment.md).

**6. Start a frontend**

```sh
task web:setup
task web:dev
```

The web app opens on `http://127.0.0.1:5173`. On first launch it asks for a
backend origin; use `http://127.0.0.1:8000`.

The desktop shell is also a pure client now:

```sh
task desktop:dev
```

It uses the same onboarding flow and does not manage a sidecar.

For the fully containerized same-machine flow instead:

```sh
task stack:build
task stack:up
```

Then open `http://127.0.0.1:4173`. The web container suggests
`http://127.0.0.1:8000` as the backend origin.

**7. Verify**

```sh
task test:db
```

## Dev Commands

| Task | What it does |
|---|---|
| `task setup` | Install dependencies |
| `task test` | Run tests |
| `task test:db` | Run tests against the local Docker Postgres test DB |
| `task check` | Lint + test |
| `task format` | Format code |
| `task db:up` | Start local Docker Postgres |
| `task db:reset` | Delete the local Docker Postgres volume |
| `task backend:up` | Start Docker Postgres + API + ordinary, interactive Chat and scheduled workers |
| `task backend:down` | Stop the Docker backend stack |
| `task stack:up` | Start Docker Postgres + API + workers + web |
| `task stack:down` | Stop the full Docker stack |
| `task db:migrate` | Apply migrations to the current `DATABASE_URL` |
| `task backend:migrate` | Apply migrations through Docker Compose |
| `task db:migrate:new -- "description"` | Create new migration |
| `task cli` | Run the Lucid CLI |
| `task web:dev` | Run the web frontend |
| `task desktop:dev` | Run the Tauri desktop client |
| `task worker` | Run the ordinary host worker, including Understanding |
| `task worker:chat` | Run the dedicated interactive Chat host worker |
| `task worker:scheduled` | Run the scheduled AI worker alongside the ordinary host worker |
| `task mcp` | Run the MCP server |

## Code Layout

```
src/lucid/
  ingest/     # content acquisition and normalization
  query/      # hybrid retrieval and answer generation
  graph/      # entity and relationship extraction
  models/     # database models
  cli/        # command-line interface
  mcp/        # MCP server
  workers/    # async background workers
```

## Linting and Testing

Linting uses Ruff (line length 99, target Python 3.13), configured in `pyproject.toml`.

Tests use pytest with pytest-asyncio in `asyncio_mode = "auto"`.

Run both together:

```sh
task check
```

## End-To-End Tests

`task e2e` starts its default Docker Postgres service and resets only the
disposable `lucid_e2e` database. When a local Postgres container is already
running on a different host port, point the harness at it instead; it will not
start a second container:

```sh
E2E_DATABASE_URL=postgresql+psycopg://lucid:lucid@127.0.0.1:19532/lucid_e2e task e2e
```

The harness rejects any database name other than `lucid_e2e` before reset.

## Style Notes

- SQL keywords are lower-case throughout.
- All public methods require docstrings.
- Files end with a newline.
