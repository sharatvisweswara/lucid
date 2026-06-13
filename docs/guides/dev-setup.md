# Development Setup

## Prerequisites

- Python 3.13+
- [uv](https://docs.astral.sh/uv/) — package manager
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

You only need this for manual runs such as `task api` against an external
`DATABASE_URL`. The normal local flow does not require editing `.env`.

**4. Pull Ollama models**

```sh
ollama pull nomic-embed-text
ollama pull gemma3:4b
```

`nomic-embed-text` is used for embeddings; `gemma3:4b` is the default LLM.

**5. Start Hermione**

```sh
task up
```

This starts an embedded Postgres per instance, runs migrations, ensures the
worker schema, and launches the API plus background worker.

Use `task up:dev` to also start the Vite UI with reload enabled.

**6. Verify**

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
| `task up` | Start the default instance (embedded Postgres + API + worker) |
| `task up:dev` | Start the default instance with the Vite UI attached |
| `task reset INSTANCE=dev` | Destroy an instance's embedded database |
| `task db:reset INSTANCE=dev` | Backward-compatible reset alias |
| `task migrate` | Apply migrations to the current `DATABASE_URL` |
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
