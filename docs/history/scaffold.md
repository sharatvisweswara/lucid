# Hermione — Project Scaffold Proposal

## Package Management

**uv** with `pyproject.toml`. Fast, handles venv creation, locking, and dependency resolution. No need for a separate `requirements.txt`.

## Python Version

3.13 (latest stable; 3.14 is available on this machine but still fresh).

## Project Layout

```
hermione/
├── pyproject.toml
├── uv.lock
├── .python-version
├── .env.example
├── alembic.ini
├── src/
│   └── hermione/
│       ├── __init__.py
│       ├── config.py              # Settings via pydantic-settings
│       ├── db.py                  # SQLAlchemy engine/session setup
│       ├── models/
│       │   ├── __init__.py
│       │   └── knowledge.py       # Core domain models (KnowledgeObject, Entity, Relationship, etc.)
│       ├── ingest/
│       │   ├── __init__.py
│       │   └── service.py         # Ingest service entry point
│       ├── workers/
│       │   ├── __init__.py
│       │   └── pipeline.py        # Background processing pipeline stubs
│       ├── query/
│       │   ├── __init__.py
│       │   └── service.py         # Query/retrieval service
│       ├── graph/
│       │   ├── __init__.py
│       │   └── service.py         # Relationship/entity service
│       ├── cli/
│       │   ├── __init__.py
│       │   └── app.py             # CLI entry point (click/typer)
│       └── mcp/
│           ├── __init__.py
│           └── server.py          # MCP server entry point
├── docker/
│   └── postgres/
│       └── Dockerfile             # Postgres + pgvector image
├── docker-compose.yml
├── migrations/
│   ├── env.py
│   └── versions/                  # Alembic migration scripts
└── tests/
    ├── __init__.py
    ├── conftest.py
    └── test_placeholder.py
```

Uses `src/` layout so `hermione` is an installable package and imports are unambiguous.

## Key Dependencies

| Package | Purpose |
|---|---|
| `sqlalchemy` | ORM and database toolkit |
| `psycopg` (v3) | Async Postgres driver |
| `alembic` | Database migrations |
| `pgvector` | pgvector SQLAlchemy integration |
| `pydantic` | Data validation, domain models |
| `pydantic-settings` | Configuration from env vars / `.env` |
| `mcp` | MCP SDK for Python |
| `typer` | CLI framework |
| `rich` | Terminal output formatting (installed with typer) |
| `procrastinate` | Postgres-backed async task queue |

These are the minimum to get the skeleton connected end-to-end. Parsing libraries (docling, etc.), embedding models, and worker frameworks will be added when those features are built.

## Dev Dependencies

| Package | Purpose |
|---|---|
| `pytest` | Testing |
| `pytest-asyncio` | Async test support |
| `ruff` | Linting and formatting (single tool) |

## Configuration

`pydantic-settings` loads from environment variables and `.env` file. Settings class in `config.py` with defaults for local development:

- `DATABASE_URL` — Postgres connection string
- `HERMIONE_LOG_LEVEL` — defaults to `INFO`

`.env.example` checked in with placeholder values. `.env` gitignored.

## Database Migrations

Alembic configured to read `DATABASE_URL` from the same config, with async support via `asyncpg`. Migrations live in `migrations/versions/`.

## Linting & Formatting

Ruff for both, configured in `pyproject.toml`:

- Target: Python 3.13
- Line length: 99
- Selected rule sets: `E`, `F`, `I`, `UP`, `B`, `SIM`
- Format: ruff's built-in formatter (black-compatible)

## Commands

| Task | Command |
|---|---|
| Create venv + install | `uv sync` |
| Run tests | `uv run pytest` |
| Lint | `uv run ruff check src/ tests/` |
| Format | `uv run ruff format src/ tests/` |
| New migration | `uv run alembic revision --autogenerate -m "description"` |
| Apply migrations | `uv run alembic upgrade head` |
| Run CLI | `uv run hermione` |
| Run MCP server | `uv run hermione-mcp` |

## Entry Points

Two console scripts defined in `pyproject.toml`:

| Script | Target | Purpose |
|---|---|---|
| `hermione` | `hermione.cli.app:main` | CLI for ingestion, querying, and admin tasks |
| `hermione-mcp` | `hermione.mcp.server:main` | MCP server for AI client integration |

## Docker Compose

Docker Compose manages infrastructure dependencies only — the app itself runs on the host via `uv run`. This keeps the dev loop fast (no image rebuilds for code changes) while giving a reproducible database.

### Services

| Service | Image | Purpose |
|---|---|---|
| `db` | Custom (pgvector/pgvector + extensions) | Postgres 17 with pgvector enabled |

The custom Dockerfile at `docker/postgres/Dockerfile` extends `pgvector/pgvector:pg17` and runs `create extension vector` on init. Data is persisted in a named volume (`hermione-pgdata`).

### Ports

| Service | Host Port | Container Port |
|---|---|---|
| `db` | 19432 | 5432 |

### Commands

| Task | Command |
|---|---|
| Start database | `docker compose up -d` |
| Stop database | `docker compose down` |
| Stop and delete data | `docker compose down -v` |
| View database logs | `docker compose logs -f db` |

### `.env.example` defaults

The compose file and app config both read from `.env`. Default `DATABASE_URL` points at the compose-managed Postgres:

```
DATABASE_URL=postgresql+asyncpg://hermione:hermione@localhost:19432/hermione
```

### Future services

As the project grows, additional compose services can be added here (e.g., a worker queue broker). For now, only the database is containerized.

## What This Proposal Does NOT Include

- Worker framework choice (Celery, arq, taskiq, etc.) — deferred until workers are built
- Any parsing/embedding/transcription libraries — added per feature
- CI/CD — no remote repo yet
- Pre-commit hooks — can be added later if wanted
