# pgembed Postgres Plan

> **Superseded.** Hermione moved back to Dockerized Postgres under the
> [backend/frontend separation plan](backend-frontend-separation.md).
> `pgembed` and the embedded-runtime code were removed in commit `a3c24e9`. This
> document is retained for historical context only.

## Feasibility

Using `pgembed` instead of Dockerized Postgres is feasible for Hermione.

Verified locally on macOS Apple Silicon with Hermione's active `uv` Python 3.13:

- `pgembed==0.2.0` installs successfully.
- It starts an embedded PostgreSQL server from a data directory under `/private/tmp`.
- Hermione's existing Alembic migrations run successfully against a `pgembed` database using a Unix-socket SQLAlchemy URL.
- The initial migration's raw `create extension if not exists vector` works, and `pg_extension` contains `vector`.

Important detail: `pgembed.list_extensions()` currently reports `pgvector: False` on macOS because its detector looks for `.so` names while the wheel ships `.dylib` files. That breaks `server.create_extension("vector")`, but it does not block Hermione because the migration uses raw SQL.

Current upstream facts:

- PyPI: `pgembed 0.2.0`, released 2026-03-18, requires Python `>=3.12`, and publishes CPython 3.12, 3.13, and 3.14 wheels for macOS ARM64, Linux, musllinux, and Windows.
- PyPI/GitHub describe it as a self-contained PostgreSQL server with bundled binaries and optional extension support.
- The README names `pgembed-pgvector`, but that package is not currently resolvable from PyPI by `uv`.

## Product Decision

Make `pgembed` the default and remove Docker from the normal local flow.

Hermione is a private, single-user, local-first app. The cleanest user flow is:

1. Run `hermione up`.
2. Hermione starts its own local Postgres.
3. Hermione runs migrations.
4. API, worker, and UI use the generated `DATABASE_URL`.
5. `hermione reset --instance X` deletes that instance's embedded database directory.

No Docker daemon, no Compose project names, no exposed Postgres port unless we later need one.

## Implementation Plan

### 1. Add the dependency

Add `pgembed>=0.2.0` to `pyproject.toml`.

Do not add `pgembed-pgvector`; it is not currently published. Rely on the bundled extension files and the existing Alembic `create extension if not exists vector`.

### 2. Introduce a tiny database runtime boundary

Replace Docker-specific launcher helpers with a small embedded Postgres boundary in `src/hermione/launcher.py`:

- `resolve_pgdata(data_root) -> Path`
- `start_postgres(data_root) -> EmbeddedPostgresHandle`
- `build_database_url(handle, database="hermione") -> str`
- `ensure_database(handle, database="hermione") -> None`
- `stop_postgres(handle) -> None`
- `delete_pgdata(data_root) -> None`

Keep this simple. The rest of Hermione should only see a normal `DATABASE_URL`.

### 3. Use the Unix socket URL directly

On macOS/Linux, `pgembed` returns a URL like:

```text
postgresql://postgres:@/hermione?host=/path/to/pgdata-or-runtime-socket
```

Convert it to SQLAlchemy's psycopg form:

```text
postgresql+psycopg://postgres:@/hermione?host=/path/to/socket
```

That URL works with Alembic and SQLAlchemy in the smoke test.

### 4. Create the app database before migrations

`pgembed` initializes with the `postgres` superuser and default `postgres` database. On first start:

1. Connect to `postgres`.
2. `create database hermione` if absent.
3. Build the app `DATABASE_URL` for `hermione`.
4. Run existing migrations unchanged.

Do not create a passworded `hermione` user unless a real need appears. Local trust auth plus a private data directory is simpler.

### 5. Rewrite `hermione up`

In `src/hermione/cli/app.py`, replace:

- dynamic DB TCP port allocation,
- `docker compose up -d`,
- `wait_for_postgres`,
- Compose stop on teardown.

With:

- start embedded Postgres at `<data_root>/pgdata`,
- create database if needed,
- write the generated Unix-socket `DATABASE_URL` to `<data_root>/.env`,
- run migrations,
- ensure Procrastinate schema,
- start API, worker, and optional UI as today,
- stop embedded Postgres on shutdown.

Keep API/UI port allocation unchanged.

### 6. Rewrite reset

Because preserving data is not required:

- Stop any running embedded server for the instance if possible.
- Delete `<data_root>/pgdata`.
- Optionally delete `<data_root>/.env`.

This replaces `docker compose down -v`.

### 7. Update tasks and docs

Update:

- `Taskfile.yml`
- `.env.example`
- `docs/guides/dev-setup.md`
- `docs/guides/api.md`
- `docs/history/scaffold.md` only if needed as historical context

Suggested task shape:

- `task up` remains the main path.
- `task db:reset INSTANCE=dev` remains destructive.
- `task db:up`, `task db:down`, `task db:reset`, and `task db:logs` should either be removed or changed to call the new Hermione commands. Avoid keeping Docker-shaped names if they no longer describe the system.

### 8. Update tests

Adjust `tests/test_launcher.py` around the new boundary:

- Data root still resolves per instance.
- Generated env file carries a socket-based `DATABASE_URL`.
- Reset deletes only that instance's `pgdata`.
- Migrations receive the generated URL.
- CLI no longer calls `docker compose`.

Add one integration-style smoke test if CI can tolerate it:

- Start `pgembed` under `tmp_path`.
- Create `hermione`.
- Run migrations.
- Assert `vector` extension exists.

If that is too heavy for every test run, mark it separately and document the command.

## Risks

- `pgembed` is young: `0.2.0`, small GitHub footprint, and some README/package mismatch around extension wheels.
- It is a binary supply-chain dependency. Pin versions in `uv.lock` and rely on PyPI trusted publishing metadata.
- Its public helper `create_extension` has a macOS detection bug for `.dylib`, so do not build Hermione logic around `pgembed.has_extension()`.
- Unix-socket URLs are less familiar than TCP URLs, but they reduce port conflicts and matched the smoke test.

## Rollout

Do this as one focused change:

1. Add `pgembed` and new launcher boundary.
2. Switch `hermione up` and `reset`.
3. Update tests and docs.
4. Run launcher unit tests.
5. Run the temporary embedded migration smoke test.
6. Run the normal test suite.
7. Delete or clearly deprecate Docker Compose flow.

No data migration is needed. Existing Docker volumes can be abandoned.
