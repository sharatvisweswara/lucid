# Phase 2 — API router + schema + app registration

## Goal

Wire the intelligence service into the HTTP layer: new router with
`GET /intelligence/recent` and `POST /intelligence/chat`; new Pydantic schemas;
hook `answer` and `search` endpoints to call `record_session` via BackgroundTasks;
register the new router in `app.py`.

## Scope

**In:**
- `src/hermione/api/schemas.py` — add 4 new models
- `src/hermione/api/routers/intelligence.py` (new) — 2 endpoints
- `src/hermione/api/routers/__init__.py` — add intelligence import + __all__
- `src/hermione/api/app.py` — add intelligence to router loop
- `src/hermione/api/routers/query.py` — add BackgroundTasks + record_session calls

**Out (explicitly):**
- Frontend changes (already complete)
- MCP server

## Files to be modified (exhaustive)

- `src/hermione/api/schemas.py` — RecentIntelligenceItemModel, ChatMessageModel,
  ChatRequest, ChatResponseModel, ChatMessageResponseModel
- `src/hermione/api/routers/intelligence.py` (new)
- `src/hermione/api/routers/__init__.py`
- `src/hermione/api/app.py`
- `src/hermione/api/routers/query.py`

## Tests to be added (already in test_intelligence.py)

- `test_get_recent_empty`
- `test_get_recent_returns_sessions`
- `test_post_chat_returns_message`
- `test_post_chat_empty_messages`
- `test_post_chat_no_user_message`
- `test_answer_records_session`
- `test_search_records_session`

## Verification criteria

- [ ] All Phase 2 tests RED before impl, GREEN after
- [ ] All 232 tests (1+12+7 new + 219 pre-existing) pass
- [ ] `GET /api/intelligence/recent` returns `[]` on empty DB
- [ ] `POST /api/intelligence/chat` with no messages returns 422
- [ ] `POST /api/answer` causes a background session row in `ask` mode

## Rollback

| Action | Time | Data risk |
|---|---|---|
| Revert app.py, query.py, schemas.py + delete intelligence.py router | 3 min | None — DB unaffected |
