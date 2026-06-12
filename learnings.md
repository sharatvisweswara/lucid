## intelligence-history — 2026-06-11

- Surprise: mock patch paths must target the import alias in the calling module (`hermione.api.routers.query._answer`), not the source module (`hermione.query.service.answer`) — local bindings are created at import time and are not intercepted by source-module patches; lesson: always patch at the call site.
- Pattern that worked: `pg_insert().on_conflict_do_update(index_elements=..., set_={"updated_at": text("now()")})` is the correct SQLAlchemy pattern for atomic upserts with a DB-side timestamp refresh.
- Pitfall avoided: ORM `__table_args__` must mirror migration constraints (CheckConstraint, index sort direction) or `alembic autogenerate` will emit spurious diffs.

## hybrid-search-relevance — 2026-06-12

- Surprise: rank-only RRF was not the whole problem; direct search also mixed in graph-expanded documents, which made search feel like related-item discovery.
- Pattern that worked: keep candidate retrieval broad, but apply simple evidence gates before fusion so weak nearest neighbors do not become "best available" results.
- Pitfall avoided: do not add a separate search service before tuning the Postgres path with real eval queries.
