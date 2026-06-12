# Tester Round 1 — intelligence-history

**Verdict: needs_revision**

Five issues require test coverage or defensive code before implementation proceeds. None
are outright blockers to implementation, but two (T1, T2) will cause silent incorrect
behavior or a 500 in production if not addressed.

---

## CRITICAL

### T1 — `POST /intelligence/chat` with empty messages list causes a runtime crash

**Trigger:** Client sends `{"messages": []}`.

**What happens:** The spec says the endpoint extracts "the last user message." With an
empty list the implementation will either raise an `IndexError`/`StopIteration` or pass
an empty string to `answer()`. Neither is handled in the spec. If it raises, FastAPI
returns an unstructured 500; if it passes `""`, `answer()` calls `embed_query("")` which
may or may not blow up depending on the embedding backend.

**Impact:** Unhandled 500 or silent garbage response with no user feedback.

**Fix:** Guard at the top of the chat handler:
```python
user_msgs = [m for m in body.messages if m.role == "user"]
if not user_msgs:
    raise HTTPException(status_code=422, detail="messages must contain at least one user message")
last_user_msg = user_msgs[-1].content
```

**Test:**
```python
async def test_post_chat_empty_messages(client):
    resp = await client.post("/api/intelligence/chat", json={"messages": []})
    assert resp.status_code == 422
```

---

### T2 — `POST /intelligence/chat` with no user-role messages records wrong preview

**Trigger:** Client sends `{"messages": [{"role": "assistant", "content": "hello"}]}`.

**What happens:** Filtering for `role == "user"` yields nothing. Without the guard from
T1 the endpoint would either crash or call `answer("")`. Even with the guard, if the
implementation naively takes `messages[-1]` regardless of role, it passes an assistant
message as the "question" to `answer()`.

**Impact:** Incorrect answer generated from assistant text, or crash.

**Fix:** Same guard as T1 — filter by role before extracting the last message.

**Test:**
```python
async def test_post_chat_no_user_message(client):
    resp = await client.post(
        "/api/intelligence/chat",
        json={"messages": [{"role": "assistant", "content": "I said something"}]},
    )
    assert resp.status_code == 422
```

---

## HIGH

### T3 — BackgroundTasks do NOT fire before the test assertion in ASGI test mode

**Trigger:** Any test that calls `POST /api/answer` or `POST /api/search` via the ASGI
test client and then immediately asserts that an `intelligence_sessions` row was written.

**What happens:** FastAPI `BackgroundTasks` are scheduled to run *after* the response is
sent. With `httpx.ASGITransport` the background tasks execute after the coroutine that
drives `client.post()` returns — but they are awaited in the same event loop iteration
that flushes the response. In practice, with `ASGITransport` in tests, background tasks
*do* run before `await client.post(...)` returns, because the ASGI lifecycle calls
`complete_response` which triggers them. However, this is an implementation detail of
Starlette's `BackgroundTasks` and is not documented as guaranteed.

The plan's verification criterion says "After `POST /api/answer`, a row exists in
`intelligence_sessions`" but no existing test in `test_api.py` validates a
BackgroundTask side-effect. If the timing assumption is wrong, the test will be
intermittently green or consistently fail.

**Concrete risk:** The test author must confirm this behavior or use an explicit
`await asyncio.sleep(0)` yield after the request to allow background task execution,
or restructure to call `record_session` directly in the unit tests and only do a
smoke-level integration test for the endpoint hook.

**Recommendation:** Add a comment in the test file explaining the ASGI BackgroundTask
execution model. Write unit tests for `record_session` and `list_recent` separately
(they already pass a session — easy to test in isolation). For endpoint tests, assert
only the response shape; validate DB side-effects only through the
`test_answer_records_session` integration test, and add a brief `await asyncio.sleep(0)`
after the request call if the row is not yet visible.

---

### T4 — `first_sentence` helper is unspecified for degenerate inputs

**Trigger:** The helper is called with: (a) `""`, (b) `"   "`, (c) a 2000-char string
with no period, (d) `".\n"` (period is the first character).

**What happens (current spec behavior):**
- `""` → `[:120]` → `""` — fine.
- `"   "` → preview is `"   "` — a whitespace-only preview is stored in the DB and
  shown in the history rail.
- No period in 2000 chars → `[:120]` cap kicks in — fine.
- `"."` is at position 0 → `text[:0]` → `""` — empty preview stored.
- `". More text"` → preview is `""` (empty) because the period is at index 0 and the
  spec says "take up to first period".

**Impact:** Empty or whitespace-only preview stored for real answers. History rail shows
blank entries.

**Fix:** After extracting via `first_sentence`, strip whitespace; if result is empty,
fall back to `text[:120].strip()`.

**Test:**
```python
@pytest.mark.parametrize("text,expected", [
    ("", ""),
    ("   ", ""),
    ("Hello world.", "Hello world"),      # strip trailing period optional
    ("Hello world", "Hello world"),       # no period, under 120 chars
    (". starts with period", ". starts with period"[:120]),  # falls back to 120-char slice
    ("A" * 200, "A" * 120),              # long, no period
])
def test_first_sentence(text, expected):
    from hermione.intelligence.service import first_sentence
    assert first_sentence(text) == expected
```

---

### T5 — Unique index on `(mode, query)` — case sensitivity creates phantom duplicates

**Trigger:** User asks "What is Python?" and later "what is python?" — same semantic
query, different casing.

**What happens:** Postgres text equality is case-sensitive by default. Both rows are
inserted as distinct entries. The history rail shows two rows for the same question.
The spec says "upsert on (mode, query)" but doesn't say queries are normalised before
storage.

**Impact:** History rail cluttered with near-duplicate entries; upsert deduplication
does not work as users expect.

**Fix:** Normalise `query` to lowercase (or a canonical form) before truncating and
storing. This is a design decision that should be made explicitly — the spec is silent.

**Recommendation:** Add to `record_session`: `query = query.strip().lower()[:500]`.
Document the normalisation choice in the service docstring.

**Test:**
```python
async def test_record_session_case_insensitive_dedup(async_session):
    await record_session("ask", "What is Python?", "preview1")
    await record_session("ask", "what is python?", "preview2")
    rows = await list_recent(limit=10)
    assert len(rows) == 1
    assert rows[0].preview == "preview2"  # last write wins
```

---

## MEDIUM

### T6 — `record_session` DB failure is fully silent to the caller (spec acknowledges this)

The spec acknowledges this in F1 and mitigates via `try/except + WARNING`. Verified
the mitigation is in scope. No additional action needed beyond confirming the
try/except is present in the implementation.

**Test:** Mock the DB session to raise `sqlalchemy.exc.OperationalError`, assert no
exception propagates and a WARNING log is emitted.

---

### T7 — `list_recent` with empty table — spec says it returns `[]`

The plan lists `test_get_recent_empty` as a test. This is straightforward and the
SQLAlchemy SELECT with LIMIT will return an empty list without error. Mark as covered
by plan, but the test must be explicitly written.

---

### T8 — `preview` field length is unbounded in the schema

**Trigger:** `answer()` returns a 10,000-word response. `first_sentence` takes up to
120 chars, which caps this. But the `preview` column in the DB table is not specified
with a max length — it could be `Text` (unbounded) or `String(N)`.

**Impact:** If `String(500)` is used (reasonable) and `first_sentence` returns exactly
120 chars, storage is fine. But if the plan changes to store `best_chunk` instead of
`first_sentence(answer)`, a 2000-char chunk would overflow a `String(255)` column.

**Recommendation:** The plan says `Text` (unbounded) for preview — confirm this in the
migration. `Text` is correct here; do not use `String(N)`.

---

### T9 — `answer()` raises inside the chat endpoint — response contract broken

**Trigger:** `query.service.answer()` raises `RuntimeError` or `httpx.TimeoutException`
inside `POST /intelligence/chat`.

**What happens:** The exception propagates up through the endpoint. FastAPI's default
error handler returns a 500. The `record_session` BackgroundTask is never registered
(it's registered after the `await answer()` call in the flow), so no history row is
written. This is acceptable behaviour — the spec doesn't say anything about recording
failed sessions — but the response the client sees needs to be a clean JSON error, not
an HTML 500 page.

**Fix:** Confirm `register_error_handlers` in `app.py` covers unhandled exceptions and
returns JSON. Looking at the existing code: `register_error_handlers` is called; check
`_common.py` or `errors.py` to confirm it returns JSON for generic 500s.

**Test:**
```python
async def test_post_chat_answer_raises(client):
    with patch("hermione.query.service.answer", side_effect=RuntimeError("boom")):
        resp = await client.post(
            "/api/intelligence/chat",
            json={"messages": [{"role": "user", "content": "hello"}]},
        )
    assert resp.status_code == 500
    assert "error" in resp.json()  # must be JSON, not HTML
```

---

## LOW

### T10 — `mode` field is a free string — no enum validation

**Trigger:** A future caller passes `mode="ASK"` (uppercase) or `mode="unknown"`.

**What happens:** Stored verbatim. History rail mode filter (if added later) would need
to know all variants. For now this is a single-user local tool and the three callers are
internal, so the risk is low.

**Recommendation:** Use a `str` column with a CHECK constraint or a Python enum for
`mode` in the model. At minimum, document the valid values (`"ask"`, `"search"`,
`"chat"`) in the service docstring.

---

## Test isolation — existing pattern is correct

The `conftest.py` uses a session-scoped fixture to create the test DB once, and an
autouse function-scoped fixture to truncate all tables between tests. `Base.metadata`
drives the truncation. This will work correctly for `intelligence_sessions` as long as
the `IntelligenceSession` model is imported before the session fixture runs — which it
will be, because `Base.metadata.create_all` picks up all subclasses at import time. No
changes needed to `conftest.py`.

The only risk: if `tests/test_intelligence.py` is collected but the model import fails
(import error in the new module), the session fixture will not create the new table.
Mitigated by the `test_model_exists` smoke test running first.

---

## Coverage note

No test runner output is available (no code exists yet — this is a design review). The
test stubs above are the primary artifact.
