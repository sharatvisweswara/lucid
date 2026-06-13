# Agentic Chat — Spec Audit

## What the user asked for

Replace the placeholder single-turn Intelligence chat with a durable multi-turn
chat backed by Agno. The smallest useful product is a persisted conversation
that survives reloads, runs one safe corpus-aware agent, stores citations, and
shows up in the Recent Intelligence rail beside Ask and Search.

## Industry standard / how others do this

- Durable chat products usually separate one-shot search jobs from
  append-only conversation state because caching and replay have different data
  models.
- Agent frameworks are commonly used as orchestration runtimes, while the
  product still owns user-visible history, retry semantics, and source
  attribution.
- Retrieval tools are typically whitelisted and read-only in v1; raw database
  access is avoided because it expands the blast radius without helping the core
  user flow.

## Findings (severity-ranked)

### CRITICAL — Decisions needed before any code

None. The implementation plan already fixes the core product choices:
Hermione-owned chat tables, one Agno agent, synchronous HTTP execution in v1,
and no Agno-managed persistent memory.

### HIGH — Should fix before launch

#### F1. Chat history must not reuse `intelligence_sessions`
- **Spec said:** Ask/Search stay async one-shot sessions; Chat gets its own
  conversation model.
- **Industry standard:** Conversation state is stored separately from cached
  search runs.
- **Problem:** Reusing `intelligence_sessions` would force every recent/session
  reader to special-case append-only message history and would make retry and
  reload behavior brittle.
- **Recommendation:** Add `chat_conversations` and `chat_messages` tables and
  keep `intelligence_sessions` ask/search-only.
- **Decision required:** No.

#### F2. Citations must come from tool evidence, not model text
- **Spec said:** Do not depend on the model to produce citation objects.
- **Industry standard:** Retrieval-backed assistants capture source references
  from the retrieval/tool layer.
- **Problem:** Model-authored citations drift, hallucinate, or break when prompt
  style changes.
- **Recommendation:** Record document ids returned by tools during a run, then
  persist deduped citations on the assistant message.
- **Decision required:** No.

#### F3. Tool surface must stay read-only and narrow
- **Spec said:** The agent only gets corpus retrieval and document navigation
  tools.
- **Industry standard:** V1 chat agents ship with the minimum capability needed
  for the primary user flow.
- **Problem:** Giving the agent shell, SQL, web, or filesystem tools would turn
  a document QA feature into a broad execution surface.
- **Recommendation:** Expose only retrieval/document/relationship helpers and
  cap payload sizes.
- **Decision required:** No.

### MEDIUM / LOW

#### F4. Synchronous local-model runs may feel slow under larger prompts
- **Security surface:** No new auth or secret flow is introduced beyond the
  existing model endpoint settings.
- **Concurrency / idempotency:** Message `position` must be unique per
  conversation so concurrent appends cannot produce duplicate ordering.
- **Partial failure:** If the agent fails after the user message is stored, the
  assistant slot still needs a persisted failed state so retry has a stable
  target.
- **Cost impact:** Local Ollama cost is operator hardware time; remote providers
  depend on the configured `llm_model` and token pricing, so cost estimates here
  are guesses until a concrete provider is selected.
- **Rollback safety:** This is additive schema and route work. Rolling back is a
  code revert plus dropping the new tables in a follow-up migration if needed.

## Open questions for the user

- [INFORMATIONAL] Streaming is explicitly deferred. I will implement the stable
  non-streaming path first and leave SSE out of scope.
