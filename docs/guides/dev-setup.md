# Development Setup

## Prerequisites

- Python 3.13+
- [uv](https://docs.astral.sh/uv/) — package manager
- [Docker](https://docs.docker.com/get-docker/) — for Postgres
- [Ollama](https://ollama.com/) — for local AI models

## Setup

**1. Clone the repo**

```sh
git clone <repo-url>
cd hermione
```

**2. Install dependencies**

```sh
task setup
```

This runs `uv sync`, creates a virtualenv, and installs all dependencies.

**3. Configure environment**

```sh
cp .env.example .env
```

The defaults work for local development — no changes needed unless you're using non-default ports or credentials.

**4. Start the database**

```sh
task db:up
```

Starts Postgres 17 + pgvector via Docker Compose on port 19432. Data is persisted in the `hermione-pgdata` Docker volume.

Default connection string: `postgresql+psycopg://hermione:hermione@localhost:19432/hermione`

**5. Apply migrations**

```sh
task migrate
```

Runs `alembic upgrade head` to bring the schema up to date.

**6. Pull Ollama models**

```sh
ollama pull nomic-embed-text
ollama pull gemma3:4b
```

`nomic-embed-text` is used for embeddings; `gemma3:4b` is the default LLM.

**7. Verify**

```sh
task test
```

## Dev Commands

| Task | What it does |
|---|---|
| `task setup` | Install dependencies |
| `task test` | Run tests |
| `task check` | Lint + test |
| `task format` | Format code |
| `task db:up` | Start database |
| `task db:down` | Stop database |
| `task db:reset` | Destroy and recreate database |
| `task migrate` | Apply migrations |
| `task migrate:new -- "description"` | Create new migration |
| `task cli` | Run the Hermione CLI |
| `task mcp` | Run the MCP server |

## Code Layout

```
src/hermione/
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

## Style Notes

- SQL keywords are lower-case throughout.
- All public methods require docstrings.
- Files end with a newline.
