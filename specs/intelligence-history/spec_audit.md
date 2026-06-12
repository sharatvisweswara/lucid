# intelligence-history — Spec Audit

## What the user asked for

Persist Intelligence page sessions (Ask/Search/Chat) so a history rail can list
recent queries. This requires a new DB table, a SQLAlchemy model, a service
module with upsert + list functions, two new FastAPI endpoints
(`GET /intelligence/recent`, `POST /intelligence/chat`), and hooks into the
existing `/api/answer` and `/api/search` routes to fire background record tasks.

## Industry standard / how others do this

- Search engines (Algolia, Elasticsearch) use a thin activity log appended on
  each query, never mutated. History is ordered by created_at DESC.
- Chat platforms (Slack, Discord) deduplicate per conversation thread rather
  than per query, but for single-user local tools an upsert on (mode, query)
  is sensible to avoid clutter from repeated searches.
- FastAPI background tasks are the idiomatic way to fire-and-forget persistence
  after returning a response; they run in the same process/event loop, not in a
  separate thread, which matters for async DB calls.

## Findings

### CRITICAL — Decisions needed before any code

No CRITICAL findings. The spec is clear and well-bounded for a single-user
local tool.

### HIGH — Should fix before launch

#### F1. BackgroundTask runs in the same async event loop — DB errors surface nowhere
- **Spec said:** Use FastAPI `BackgroundTasks` for fire-and-forget `record_session`.
- **Industry standard:** Background tasks in FastAPI run on the same event loop
  as the request; exceptions are silently swallowed by the framework unless
  explicitly caught.
- **Problem:** An unhandled exception in `record_session` (e.g., DB down) will
  be logged at ERROR level by uvicorn but the caller sees nothing. For a
  single-user local tool this is acceptable, but the service function should
  catch and log exceptions rather than letting them propagate into the task
  runner.
- **Recommendation:** Wrap the DB operation in a try/except in `record_session`
  and log failures at WARNING level.
- **Decision required:** [INFORMATIONAL] — will add logging; no user decision
  needed.

#### F2. Unique index on (mode, query) with long text — potential index size / performance
- **Spec said:** `UNIQUE INDEX on (mode, query)`.
- **Industry standard:** Postgres B-tree index on unbounded TEXT is fine up to
  ~2KB per indexed value; queries longer than that will raise `index row size
  exceeds maximum`. Typical search queries are well under this limit, but
  programmatic use could craft long ones.
- **Problem:** Upsert ON CONFLICT requires the conflicting column(s) to be
  indexed; an overly long `query` string could fail with `index row too large`.
- **Recommendation:** Truncate `query` at the service layer to 500 chars before
  persist. This matches a typical search-history UX limit and keeps the index
  safe.
- **Decision required:** [INFORMATIONAL] — will truncate at 500 chars in
  `record_session`.

### MEDIUM / LOW

#### F3. `POST /intelligence/chat` is single-turn only
- The spec explicitly calls this out as a simplified implementation. The
  response wraps the same RAG `answer()` call. Multi-turn context is deferred.
  [INFORMATIONAL] — no user decision needed.

#### F4. `source_name` missing from `SearchResult` model
- `SearchResult` in `query/service.py` has no `source_name` field, but
  `SearchResultModel` in schemas.py does with `source_name: str = ""`. The
  mapping already defaults to `""`, so this is not a regression. [INFORMATIONAL]

#### F5. Security surface — single-user local tool
- No auth, no PII in session rows (queries are user-typed, not secrets).
  Sessions are never shared or exposed to external callers. No security concern.

#### F6. Concurrency / idempotency
- Single-user tool; concurrent upserts on the same (mode, query) are harmless
  thanks to `ON CONFLICT DO UPDATE`. Idempotent by design.

#### F7. Cost — no AI calls in the new code paths
- `record_session` and `list_recent` are pure DB. `POST /intelligence/chat`
  reuses the existing `answer()` call which already calls the LLM; no
  additional model cost introduced.

#### F8. Rollback
- Migration is purely additive (new table). Downgrade drops the table; no
  data from other tables is affected. Safe at any time.

## Open questions for the user

None. All questions are [INFORMATIONAL] and resolved inline above.
