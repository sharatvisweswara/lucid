# intelligence-history — Master Plan

## Context

The Intelligence page (Ask / Search / Chat modes) needs a history rail. When a
user runs a query, a session row is written to `intelligence_sessions` and the
`GET /intelligence/recent` endpoint returns the 20 most-recent rows. A new
`POST /intelligence/chat` endpoint provides the Chat mode backend. Both write
to the same sessions table so history is unified across all three modes.

## Scope

**In:**
- `intelligence_sessions` DB table + Alembic migration
- `IntelligenceSession` SQLAlchemy model
- `src/hermione/intelligence/` service module (`record_session`, `list_recent`)
- `src/hermione/api/routers/intelligence.py` router (2 endpoints)
- New Pydantic schemas in `src/hermione/api/schemas.py`
- Hooks in `src/hermione/api/routers/query.py` (`answer`, `search` endpoints)
- Router registration in `src/hermione/api/app.py`
- Tests in `tests/test_intelligence.py`

**Out (explicitly):**
- True multi-turn chat context — deferred; Chat is single-turn RAG today
- History deletion / search / filtering endpoints
- Any UI changes
- MCP server changes

## Architecture

```
Browser
  │
  ├─ GET /api/intelligence/recent
  │       │
  │       └─ intelligence.service.list_recent()
  │               └─ SELECT * FROM intelligence_sessions ORDER BY updated_at DESC LIMIT 20
  │
  ├─ POST /api/intelligence/chat  {messages, source_type?}
  │       │
  │       ├─ validate: filter messages by role=="user"; 422 if none
  │       ├─ query.service.answer(last_user_msg)  ←── existing RAG path
  │       ├─ return ChatResponseModel
  │       └─ BackgroundTask: record_session("chat", msg, preview)
  │
  ├─ POST /api/answer  (existing)
  │       ├─ query.service.answer()               ←── unchanged
  │       └─ BackgroundTask: record_session("ask", question, preview)
  │
  └─ POST /api/search  (existing)
          ├─ query.service.search()               ←── unchanged
          └─ BackgroundTask: record_session("search", query, preview)

record_session (upsert — must use atomic INSERT ... ON CONFLICT DO UPDATE):
  normalized_query = query.strip().lower()[:500]
  INSERT INTO intelligence_sessions (mode, query, preview, ...)
  ON CONFLICT (mode, query)
  DO UPDATE SET preview = EXCLUDED.preview, updated_at = now()
  — implemented with sqlalchemy.dialects.postgresql.insert().on_conflict_do_update()
  — session-autonomous: opens its own async_session(), never accepts a session param
  — wrapped in try/except; failures logged at WARNING level, never propagate
```

## Sensitive surface inventory

- `intelligence_sessions` table: stores user-typed queries and preview snippets.
  Single-user local tool; no external exposure.
- `query.py` answer/search endpoints: adding a `BackgroundTasks` parameter does
  not change the response contract — only adds a side-effect.

## Phases

### Phase 0 — DB migration + model

**Goal:** Add `intelligence_sessions` table; add `IntelligenceSession` model.

**Steps:**
1. Write the migration file manually in `migrations/versions/` with a fresh hex
   prefix (do NOT use `task migrate:new` — that runs autogenerate which will
   diff existing tables and may produce noise). Pick a prefix not already used.
2. Add `IntelligenceSession` to `src/hermione/models/knowledge.py`.

Schema notes:
- `id UUID PRIMARY KEY DEFAULT gen_random_uuid()`
- `mode VARCHAR(16) NOT NULL` with `CHECK (mode IN ('ask', 'search', 'chat'))`.
- `query TEXT NOT NULL` — no `String(N)` limit; index-overflow mitigated by
  truncation in the service layer, not in the DB column.
- `preview TEXT NOT NULL DEFAULT ''` — `Text`, not `String`.
- `created_at TIMESTAMPTZ NOT NULL DEFAULT now()` — present for future retention
  cleanup; do not omit.
- `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()` — floats re-run queries to top
  of history; updated with `func.now()` (DB-side) in the upsert `set_` dict.
- Unique index on `(mode, query)` using the exact column values (normalized in
  service layer before insert).
- Note: `preview` may contain PII extracted from source documents; if a source
  document is deleted, its preview snippet in this table is not auto-cleaned.
  Documented for future follow-up; out of scope here.

**Files modified:**
- `migrations/versions/<hex>_intelligence_sessions.py` (new)
- `src/hermione/models/knowledge.py` (add model)

**Tests added:**
- `tests/test_intelligence.py` — `test_model_exists`: smoke test that the
  model can be imported and its `__tablename__` is correct.

**Verification:** `Base.metadata.tables` contains `intelligence_sessions`; test
suite green.

**Rollback:** Drop migration file; revert model change. Pure additive change —
no existing tables affected.

### Phase 1 — Intelligence service

**Goal:** `record_session` upsert and `list_recent` query.

**Steps:**
1. Create `src/hermione/intelligence/__init__.py`.
2. Create `src/hermione/intelligence/service.py` with both functions.

Implementation requirements:
- `record_session` is session-autonomous: calls `async_session()` internally,
  never accepts a session parameter. Matches the pattern in `query/service.py`.
- Upsert uses `sqlalchemy.dialects.postgresql.insert().on_conflict_do_update(
    index_elements=["mode", "query"], set_={"preview": ..., "updated_at": ...}
  )` — a single atomic statement, never ORM merge or two-step select/insert.
- Normalise query before upsert: `query.strip().lower()[:500]`.
- `first_sentence(text)` helper: after extracting the candidate (first period
  followed by a space, or 120 chars), `.strip()` the result; if empty, fall back
  to `text[:120].strip()`.
- Wrap the entire DB block in `try/except Exception as e: log.warning(...)`
  so exceptions never propagate out of background tasks.

**Files modified:**
- `src/hermione/intelligence/__init__.py` (new)
- `src/hermione/intelligence/service.py` (new)

**Tests added:**
- `tests/test_intelligence.py` — `test_record_session_insert`,
  `test_record_session_upsert`, `test_list_recent_ordering`,
  `test_list_recent_limit`, `test_record_session_case_insensitive_dedup`,
  `test_record_session_db_error` (mock session raises OperationalError; assert
  no exception escapes + WARNING logged),
  `test_first_sentence` (parametrized: empty string, whitespace-only, leading
  period, long no-period string).

**Verification:** All new tests RED before impl, GREEN after. Full suite green.

**Rollback:** Delete the two new files. No DB changes in this phase.

### Phase 2 — API router + schema + app registration

**Goal:** Two new endpoints + schemas; hook existing endpoints; register router.

**Steps:**
1. Add schemas to `schemas.py`:
   - `RecentIntelligenceItemModel`: `id: uuid.UUID`, `mode: str`, `query: str`,
     `preview: str`, `updated_at: datetime`
   - `ChatMessageModel`: `role: str`, `content: str`
   - `ChatRequest`: `messages: list[ChatMessageModel]`,
     `source_type: str | None = None`
   - `ChatResponseModel`: `message: ChatMessageResponseModel`
   - `ChatMessageResponseModel`: `id: str`, `role: str`, `content: str`,
     `citations: list[Citation]`
2. Create `src/hermione/api/routers/intelligence.py`.
   - Chat endpoint must: filter `messages` by `role == "user"`; raise
     `HTTPException(status_code=422)` if no user message; extract last user
     message content; call `answer()`; return `ChatResponseModel`.
3. Update `src/hermione/api/routers/__init__.py` — add `intelligence` to
   imports and `__all__`.
4. Add `intelligence` to the router loop in `app.py`.
5. Update `query.py` — add `BackgroundTasks` to `answer` and `search`,
   call `record_session`.

**Files modified:**
- `src/hermione/api/schemas.py`
- `src/hermione/api/routers/intelligence.py` (new)
- `src/hermione/api/routers/__init__.py`
- `src/hermione/api/app.py`
- `src/hermione/api/routers/query.py`

**Tests added:**
- `tests/test_intelligence.py` — `test_get_recent_empty`,
  `test_get_recent_returns_sessions`, `test_post_chat_returns_message`,
  `test_post_chat_empty_messages` (assert 422),
  `test_post_chat_no_user_message` (assert 422),
  `test_answer_records_session` (with `await asyncio.sleep(0)` after client
  call; comment explaining ASGI BackgroundTask lifecycle),
  `test_search_records_session` (same pattern).

**Verification:** All new tests RED before impl, GREEN after. Full suite green.

**Rollback:** Revert `app.py`, `query.py`, `schemas.py`; delete
`intelligence.py` router.

## TDD plan

All tests in `tests/test_intelligence.py`. Layers:
- **Unit:** `test_model_exists` (import smoke)
- **Integration:** all others (hit the test DB via `async_session`; use the
  ASGI test client for endpoint tests)

Tests are written FIRST, confirmed RED, then implementation makes them GREEN.

## Verification criteria

- [ ] All new tests pass
- [ ] Zero regressions in the pre-existing suite
- [ ] `GET /api/intelligence/recent` returns `[]` on empty DB
- [ ] After `POST /api/answer`, a row exists in `intelligence_sessions` with
  `mode="ask"`
- [ ] After `POST /api/search`, a row exists with `mode="search"`
- [ ] `POST /api/intelligence/chat` returns a message with `role="assistant"`
- [ ] Re-running the same query updates `updated_at`, not a new row

## Risk audit

- **F1 (HIGH):** `record_session` exceptions silently swallowed → mitigated by
  try/except + WARNING log inside the function.
- **F2 (HIGH):** Long query text could exceed B-tree index limit → mitigated by
  500-char truncation in `record_session`.
- **F3 (MEDIUM):** Chat is single-turn — explicitly deferred.

## Decisions made

- `IntelligenceSession` added to `knowledge.py` (not a new file) — consistent
  with how all other models live.
- Migration hex prefix `c7f2d9e1a4b8` — visually distinct from existing
  prefixes; last migration is `f3a9c1d2e8b5`, so this advances the sequence.
- `query` field truncated at 500 chars in `record_session` to keep index safe.
- `first_sentence` helper: take up to first period or 120 chars, whichever is
  shorter — as specified.
- Chat endpoint returns citations from the `answer()` sources.

## Cost analysis

- No AI model calls added. `record_session` is a single upsert; `list_recent`
  is a single SELECT. Negligible DB cost.

## Open questions for the user

None.
