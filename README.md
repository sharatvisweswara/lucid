# Lucid

Lucid is a private, single-user knowledge engine for your documents, notes, and
personal information streams. It turns captured content into a searchable
library with summaries, entities, and source-backed answers, accessible through
a web app, desktop client, CLI, or MCP-compatible AI client.

Local-first means you control the backend, database, and model endpoints. Run
everything on one machine or connect clients to your own private server. Local
inference uses Ollama; OpenRouter and OpenAI are optional hosted providers.

## What you can do

- Capture files, web pages, and notes; normalize documents with Docling and web
  content with trafilatura.
- Connect RSS and IMAP email sources for background ingestion and triage.
- Review incoming items in an inbox, read summaries, and organize your library.
- Search with combined vector and full-text retrieval, metadata filters, and
  reciprocal rank fusion; ask questions grounded in retrieved sources.
- Explore extracted entities and document relationships, with entity aliases
  and merge controls.
- Use the same corpus through the web UI, Tauri desktop app, HTTP CLI, and MCP
  tools.

Document Understanding is always required: captured inputs remain processing
until their current analysis and summary are complete. A complete result may
have no findings. See the [Understanding guide](docs/guides/document-understanding.md)
for model setup, progress and retry. See the [roadmap](docs/roadmap.md) for current status
and the [product vision](docs/vision.md) for the longer-term direction.

In **Settings → Models & providers**, General models serve chat and summaries,
Decision controls classification, and Extraction covers both structured objects
and verified entity extraction. Verified entity extraction recognizes and checks
mentions for the graph; the former standalone General extractor has been removed.
Mentions are document-local unless an explicit alias or unambiguous curated
identity matches. A generated same-topic link needs two shared entity IDs and is
a navigation signal to review against the sources.

## Quick start

Run these commands from the repository root. The containerized path needs
Docker with Compose **2.24.4 or newer**, Python 3 for model preparation, and a
running Ollama server. Node.js is optional for this path.

Pull the default local models:

```sh
ollama pull nomic-embed-text
ollama pull llama3.2:3b
ollama pull tev1:0.8b-mxfp8
ollama pull numind/nuextract3:Q4_K_M
python3 scripts/prepare-understanding.py --base-url http://127.0.0.1:11434
```

Build the services and provision the private configuration:

```sh
docker compose build api worker interactive-chat scheduled-ai migrate web
scripts/docker/setup.sh
```

The setup script creates `.env` from [.env.example](.env.example) and generates
the encryption key used for connector credentials. Repeating it preserves the
existing key and settings. Keep `.env` private and back it up with the database.

Edit `.env` to confirm your model endpoints and installed model names. Defaults
use `http://host.docker.internal:11434/v1` to reach Ollama from containers;
that endpoint must be reachable from your container runtime. Then check model
connectivity and start the stack:

```sh
docker compose run --rm --no-deps api /app/.venv/bin/python scripts/docker/check_config.py --models
docker compose up -d
```

Startup brings up Postgres, applies the database and task-queue migrations, and
starts the API, ordinary, interactive Chat and scheduled workers, and web client. Open **http://127.0.0.1:4173** and select
**http://127.0.0.1:8000** as the backend origin during onboarding.

Use the **Go back** button in the top bar to return to the previous view. Its
shortcut is **Command+[** on macOS and **Alt+Left** on Windows and Linux. The
shortcut leaves text inputs and open dialogs or menus to their own keyboard
handling; it does nothing when there is no previous view in Lucid.

```sh
docker compose logs -f api worker  # Inspect backend activity
docker compose down              # Stop the stack; retain the database volume
```

Services publish on loopback by default. For a separate private server, use the
[server release guide](docs/guides/server-release.md). See
[backend deployment](docs/guides/backend-deployment.md) for configuration,
model connectivity, and operational details, and
[backup and restore](docs/guides/backup-restore.md) before storing valuable data.

## Use the CLI or MCP

With Python **3.13+** and `uv` installed, install the Python dependencies and
point the CLI at a running backend:

```sh
uv sync
uv run lucid endpoint set http://127.0.0.1:8000
uv run lucid endpoint diagnostics
uv run lucid ingest note "Review the retrieval design on Friday" --title "Design review"
uv run lucid ingest file ./paper.pdf
uv run lucid query search "retrieval design"
uv run lucid query answer "What should I review on Friday?"
```

The CLI uses HTTP for corpus operations. MCP runs beside the backend and exposes
tools for capture, retrieval, answers, entities, and feeds over stdio. Start it
with `uv run lucid-mcp` from a configured backend checkout, or use the documented
SSH stdio launcher for a remote server. See the [CLI reference](docs/guides/cli.md)
and [MCP guide](docs/guides/mcp.md) for details.

## Development

Install Python 3.13+, `uv`, and the Task runner. Frontend development also needs
Node.js and npm; desktop builds require the Tauri platform prerequisites and
Rust toolchain.

```sh
task setup
task web:setup
task web:dev      # Frontend dev server; connect to the running backend
```

The [development guide](docs/guides/dev-setup.md) covers backend setup and manual
Python execution. Common checks and build commands are defined in
[Taskfile.yml](Taskfile.yml):

| Command | Purpose |
| --- | --- |
| `task lint` | Run Ruff on the Python code |
| `task test:db` | Run backend tests against the local Docker test database |
| `task check` | Run Python lint and tests using the configured test environment |
| `npm --prefix web test` | Run frontend unit tests |
| `task web:build` | Type-check and build the production web client |
| `task e2e` | Run the deterministic integration suite |
| `task desktop:dev` | Run the Tauri desktop client |

## Architecture and code layout

The FastAPI HTTP API and MCP server wrap shared Python services. Postgres with
pgvector stores the corpus, retrieval indexes, entities, and relationships;
Procrastinate uses the same database for background jobs. Web, desktop, and CLI
clients connect independently of the backend lifecycle.

| Path | Contents |
| --- | --- |
| `src/lucid/` | Backend services, HTTP API, MCP server, CLI, and workers |
| `web/` | React and TypeScript frontend |
| `src-tauri/` | Tauri desktop shell |
| `migrations/` | Alembic database migrations |
| `tests/` | Backend tests |
| `deploy/` | Server deployment configuration and launchers |
| `docs/` | Architecture, guides, roadmap, and implementation plans |

Start with the [architecture overview](docs/ARCHITECTURE.md),
[HTTP API guide](docs/guides/api.md), or
[source setup guide](docs/guides/source-setup.md). Optional capabilities are
covered in the [document understanding](docs/guides/document-understanding.md),
[document connections](docs/guides/document-connections.md),
[Privacy](docs/guides/privacy-source.md), and
[Plaid](docs/guides/plaid-source.md) guides.
