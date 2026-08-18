# Agentic Chat — Master Plan

## Context

Hermione already has a clean Intelligence page and a placeholder chat bubble
UI, but the backend treats chat as a throwaway single-turn answer. The feature
is to make chat a real product surface: durable conversations, stored messages,
safe agent tools, and reloadable state that fits the existing three-pane web
app.

## Scope

**In:** new chat tables, Agno-backed chat service, safe corpus tools, new chat
conversation routes, recent-rail union support, frontend conversation data
types, HTTP/mock clients, Intelligence page chat persistence, retry UI/tests.

**Out (explicitly):** streaming SSE, background workers for chat, source-kind
filtering, delete/archive policy for chat, multi-agent planning, Agno-managed
persistent memory.

## Threat model / requirements / constraints

The agent may read corpus-derived content, but that content is untrusted. The
runtime must ignore instructions inside documents that attempt to alter system
behavior. The agent must not gain arbitrary shell, SQL, filesystem, or network
tools. Ask/Search behavior and their tests must stay intact.

## Architecture

```text
┌──────────────┐     ┌──────────────────────┐     ┌───────────────────┐
│ Intelligence │────▶│ FastAPI chat routes  │────▶│ Chat service      │
│ Page / rail  │     │ /api/intelligence/*  │     │ persistence + run │
└──────────────┘     └──────────────────────┘     └───────────────────┘
         │                                                 │
         │                                                 ├──────────────▶ chat tables
         │                                                 └──────────────▶ Agno agent
         │                                                                      │
         └──────────────────────────────────────────────────────────────────────▶ safe corpus tools
```

## Sensitive surface inventory

- `src/hermione/models/knowledge.py` — new conversation/message ORM models
- `migrations/versions/` — additive chat tables migration
- `src/hermione/chat/` — agent, prompts, tools, orchestration
- `src/hermione/api/schemas.py` — new response/request shapes
- `src/hermione/api/routers/intelligence.py` — new chat routes and recent union
- `src/hermione/intelligence/service.py` — ask/search recents remain unchanged but
  may gain a union helper boundary
- `web/src/data/*` — types, hooks, HTTP/mock clients
- `web/src/pages/IntelligencePage.tsx` — persisted chat session flow
- `web/src/components/intelligence/ChatThread.tsx` — failed/pending assistant UI

## Phases

### Phase 1
- **Goal:** Land the durable backend model and API shape.
- **Steps:** add Agno dependency and chat package; add migration and ORM models;
  implement conversation/message CRUD, agent orchestration, retry flow, and new
  routes; update recent intelligence union.
- **Files modified:** backend Python modules, migration, backend tests.
- **Tests added:** model/service/router/agent/tool tests.
- **Verification:** API tests cover create/load/send/retry/recent flows.
- **Rollback:** revert the migration/code; Ask/Search remain isolated.

### Phase 2
- **Goal:** Bind the existing chat UI to persisted conversations.
- **Steps:** add frontend chat conversation types, client methods, hooks, mock
  persistence, route-driven chat loading, pending/failed assistant states.
- **Files modified:** `web/src/data/*`, `web/src/pages/IntelligencePage.tsx`,
  `web/src/components/intelligence/ChatThread.tsx`, related tests.
- **Tests added:** HTTP/mock client tests and Intelligence page interaction
  tests.
- **Verification:** first message creates a conversation, reload restores it,
  follow-up messages append, retry updates failed assistant in place.
- **Rollback:** revert frontend patch; backend routes remain additive.

## Risk audit

- **HIGH:** Agno API mismatches would block runtime integration. Mitigation:
  keep the agent wrapper thin and test it behind mocks.
- **MEDIUM:** Recent-intelligence ordering must remain coherent across chat and
  ask/search timestamps.
- **MEDIUM:** The test database currently builds from ORM metadata, so new ORM
  constraints must mirror the migration exactly to avoid drift.

## Decisions made

- Keep `intelligence_sessions` ask/search-only.
- Keep v1 chat synchronous inside the HTTP request.
- Use Agno only for the model loop; Hermione owns conversation state.
- Capture citations from tool evidence, not generated Markdown.

## Cost analysis

- Database cost is negligible: two additive tables and small JSONB citation/tool
  blobs.
- Model cost depends on the configured LLM backend. With local Ollama the direct
  monetary cost is effectively zero; with a remote provider it scales with the
  existing `llm_model` token usage. Exact numbers are unknown without a concrete
  provider choice.

## Open questions for the user

None. The plan matches the approved design and contains no irreversible product
decision beyond additive schema work.

## TDD plan

- Backend: start with service/router tests for persistence and failure behavior,
  then fill in the implementation.
- Frontend: add client and page tests around create/load/send/retry flows before
  final UI cleanup.

## Verification criteria

- Ask/Search existing flows still pass.
- Chat conversations persist across reload.
- Follow-up messages use prior transcript context.
- Assistant citations come from tool evidence and still open document detail.
- Recent Intelligence includes chat conversations.

## Optional local Ollama smoke test

`tests/test_chat_ollama_e2e.py` is opt-in and is skipped unless
`HERMIONE_OLLAMA_E2E=1` is set. It probes the configured local Ollama server,
requires the configured chat model to advertise `tools`, seeds a disposable
corpus document, runs one real chat turn, and verifies that
`retrieve_context` or `search_documents` was called and its document citation
was persisted.

The test database fixture recreates `hermione_test`, so start the test
Postgres service first. Pull both a tool-capable chat model and the configured
embedding model, then run:

```sh
task db:up
ollama pull llama3.2:3b
ollama pull nomic-embed-text
HERMIONE_OLLAMA_E2E=1 task test -- tests/test_chat_ollama_e2e.py -q
```

The chat model and endpoints follow the normal settings. For a different local
tool-capable model, configure `LLM_OLLAMA_MODEL` (or `CHAT_LLM_MODEL`) and, if
needed, `LLM_OLLAMA_BASE_URL`, `CHAT_LLM_BASE_URL`, `EMBEDDING_BASE_URL`, and
`EMBEDDING_MODEL` before running the command. A missing Ollama server, chat
model, embedding model, or tool capability produces a clear pytest skip; no
network-dependent Ollama call is added to default CI.
