# Intelligence Page — Implementation Plan

## Status

Partially implemented. The mode switcher, Ask answer + Foundational Sources
card, Search results list, durable Chat, Recent Intelligence history rail,
history persistence/API, richer search result cards, scoped queries, and
resume/re-run actions are working. The remaining work is the synthesized report
view described in Phase 3 below.

**Phase 3 is an approval-gated implementation plan.** It is ready to build, but
no production code, migration, or rollout work may start until the user
explicitly approves this phase.

Reference prototypes: `local/intelligence_unified_ask_mode/`,
`local/intelligence_search_mode_results/`, `local/intelligence_history_left_nav/`.

---

## What's done

- Mode tabs (Ask / Search / Chat) with shared query input
- Ask mode: RAG answer rendered as markdown + Foundational Sources card grid
  (document-level, shows `summary`)
- Search mode: result list with keyword highlighting, source icon, match score
- Search mode: paginated richer result cards with count, latency, metadata
- Chat mode: durable, streamed threaded messages with per-message citation list
- Recent Intelligence history rail
- `GET /api/intelligence/recent`
- Ask/search session persistence and chat conversation rows in recent history
- `POST /api/search` pagination (`limit`, `offset`) plus `total_count` and
  `search_latency_ms`
- Ask answer Markdown copy with linked citation list and clipboard failure feedback
- Recent Ask/Search actions for one-click re-run and continuation as chat

---

## Shipped phases

### Phase 1 — Recent Intelligence history rail — shipped

Both prototypes show a history list as a secondary column inside the Intelligence
page (not the global nav). The `intelligence_search_mode_results` prototype
renders it most clearly: a scrollable center column with one card per past
session, each card showing a mode icon + label, query title, preview, timestamp,
and active-state styling.

Shipped across the June 11 intelligence-history commits and later Chat commits:
`intelligence_sessions`, `GET /api/intelligence/recent`, the
`RecentIntelligenceRail`, Ask/Search history persistence, and durable Chat rows
all exist. One-click “Ask again” and “Continue as chat” actions shipped on
2026-08-10 with focused interaction coverage and preserved session scope.

### Phase 2 — Richer search result cards — shipped

The `intelligence_search_mode_results` prototype called for richer result
metadata, result count and latency, source/type treatment, and pagination.

Shipped on 2026-07-30:

- `POST /api/search` accepts `limit` and `offset` and returns `results`,
  `total_count`, `limit`, `offset`, and `search_latency_ms`.
- Search sessions persist that richer payload and the frontend reuses it for the
  first page.
- `SearchResults` shows result-count + latency, document-type icon treatment,
  score-derived relevance badges, source classification, and `Load more`.
- Regression coverage exists across backend route/worker/query tests and
  frontend card rendering tests.

---

## Phase 3 — Source-backed synthesized reports

### Approval gate

**Do not begin this phase without explicit user approval.** Approval authorizes
one additive database migration plus the API, worker, web, mock, and test work
below. There are no unresolved product choices hidden behind this gate: the
following decisions are the v1 contract to implement.

### User outcome

After receiving a useful Ask answer, the user can choose **Generate report** to
turn that same question and scope into a durable, long-form synthesis. The
result is a readable report whose executive summary and every substantive
section link to the exact retrieved source excerpts that supported it. It is a
deeper reading artifact, not a new way to search or converse with the corpus.

### Fixed product decisions

| Area | Decision |
|---|---|
| Entry point | Add **Generate report** only to a ready Ask session with a non-empty query. It creates a report from that Ask session’s query and persisted scope. Search and Chat do not grow report actions in v1. |
| Intelligence modes | Keep the shipped Ask / Search / Chat tabs exactly as they are. A report is a separate resource and viewer reached from Ask and Recent Intelligence, not a fourth mode or a Chat replacement. |
| Retrieval | The report worker reruns the existing scoped hybrid `search_chunks()` retrieval for the Ask query. It preserves the source session’s exact `QueryScope`; it does not silently widen the corpus or use Chat’s agent tools. |
| Evidence budget | Use the top 12 retrieved chunks, cap each prompt excerpt at 1,200 characters, and build the evidence map in rank order. This is sufficient for a focused v1 while bounding local-model context. |
| Generation | Use the shared `settings.llm_provider_config` path used by Ask, not Chat’s optional provider overrides. Make one structured-output call at low temperature with a fixed 1,800-token maximum. Do not expose a report-specific model, temperature, or source-count control in v1. |
| No evidence | If scoped retrieval returns no chunks, complete the report as an explicit empty-evidence result without calling the LLM. The UI says that no eligible sources were found; it must not invent a report or sources. |
| Failure and retry | Follow the existing intelligence lifecycle: `pending` → `processing` → `ready` or `failed`. Record a safe provider/validation error, show it in the viewer, and provide an explicit **Retry** that reuses the report row and its frozen query/scope. No automatic retry. |
| History and resume | Reports appear in Recent Intelligence as `mode: "report"`. Selecting one opens its persisted viewer at `?mode=ask&session=<source-session-id>&report=<report-id>`; reloads and restarts restore it. The viewer has a Back to Ask action. |
| Sharing and export | **Copy link** copies that local report URL only. **Download Markdown** creates a local `.md` file containing the report plus its source list. There is no public URL, hosted sharing, PDF export, bookmark state, or server-side export artifact in v1. |
| Layout | Reuse `AppShell` and its shipped rail; do not restructure the shell. The report body is a single scrollable reading surface. At `xl` and above, show a sticky source-evidence panel; below `xl`, render the same panel after the report body. |
| Privacy | Report records stay in the local Postgres database. The only external model traffic is the user’s existing configured LLM provider, exactly as for Ask. Copy link and download remain local browser actions; no telemetry, account, collaboration, or external publication is added. |

### Report contract and persistence

Add an additive `intelligence_reports` table and ORM model; do not extend the
ask/search-only `intelligence_sessions` mode constraint and do not reuse
`chat_conversations`.

| Field | Contract |
|---|---|
| `id` | UUID primary key. |
| `source_session_id` | Required foreign key to the ready Ask `intelligence_sessions` row that launched the report. |
| `query` / `scope` | Immutable copies of that Ask session’s query and JSON scope. Retry and history always use these values, even if the source session is later redone. |
| `status`, `result`, `error` | Same status vocabulary and terminal-error behavior as `IntelligenceSession`. `result` is JSONB and contains the versioned structured report contract below. |
| `created_at` / `updated_at` | Timestamps for deterministic recent-history ordering. |

Add an index on `updated_at DESC` and a unique `source_session_id` so one Ask
session has one durable report. Re-clicking Generate report returns the existing
row; Retry/Redo regenerates that row rather than creating an ambiguous duplicate.
This migration is additive and leaves existing sessions and Chat data unchanged.

The `result` payload is versioned (`schema_version: 1`) and is validated before
it is persisted or returned:

```json
{
  "schema_version": 1,
  "title": "string",
  "executive_summary": {
    "body": "Markdown string",
    "citation_ids": ["S1"]
  },
  "sections": [
    {
      "heading": "string",
      "body": "Markdown string",
      "citation_ids": ["S1", "S2"]
    }
  ],
  "sources": [
    {
      "id": "S1",
      "document_id": "UUID",
      "title": "string",
      "summary": "string",
      "chunk_id": 42,
      "section_path": "optional string",
      "page": 3,
      "order": 2,
      "text": "retrieved excerpt"
    }
  ],
  "empty_reason": null
}
```

`sources` is server-built from retrieved `ChunkResult` values, not trusted model
metadata. Preserve the full retrieved chunk in stored `text`; only the model
prompt is excerpt-capped. The model may select only the supplied `S<n>`
identifiers, after which the server retains only cited source entries in their
original retrieval order. Validate a title of at most 160 characters, an
executive summary, two to five non-empty sections, and a non-empty citation list
on every executive-summary and section entry. Every citation must point to an
evidence-map entry. Reject malformed output, unknown citation IDs, an empty
report body, or a report with no sections as a failed report rather than silently
persisting an ungrounded fallback. The empty-evidence result is the only ready
result with no sections or sources, and has a non-empty `empty_reason`.

Prompt the model to synthesize only the supplied evidence, flag uncertainty or
disagreement rather than resolving it as fact, use concise Markdown headings and
bullets where useful, and attach the supplied source IDs to each substantive
section. Treat document text as untrusted data. Do not ask it for author labels,
quotes, images, charts, numerical “quick facts,” tags, read-time estimates, or
citations formatted in prose.

### Backend and worker plan

1. Add report Pydantic schemas beside the existing intelligence models in
   `src/hermione/api/schemas.py`: create response, full report response, and
   validated result/evidence/section models. Extend the recent-item response
   union so report rows use `mode: "report"` without changing the valid session
   modes.
2. Add the migration and `IntelligenceReport` ORM model in
   `src/hermione/models/knowledge.py`. Add a focused
   `src/hermione/intelligence/reports.py` service for find-or-create, fetch,
   transition, retry, and recent-list operations. Keep the existing
   `intelligence/service.py` contract for Ask/Search intact.
3. Add thin routes in `src/hermione/api/routers/intelligence.py`:
   - `POST /api/intelligence/sessions/{session_id}/report` returns `202` for a
     newly queued report and `200` for its existing row. It accepts only a ready
     Ask session and returns `409` for pending/failed source sessions and `422`
     for non-Ask sessions.
   - `GET /api/intelligence/reports/{report_id}` is the polling/reload target.
   - `POST /api/intelligence/reports/{report_id}/redo` resets the existing row
     to pending and defers the worker.
   - Extend `GET /api/intelligence/recent` to merge report rows with current
     Ask/Search/Chat rows by `updated_at`, retaining the existing limit and
     ordering behavior.
4. Add `run_intelligence_report` to `src/hermione/workers/intelligence.py` (or
   a focused neighboring report worker) on the existing `intelligence` queue.
   It marks processing, reconstructs `QueryScopeModel` from the frozen scope,
   retrieves the bounded evidence set, handles empty evidence without an LLM
   call, invokes a narrowly scoped structured-report helper in
   `src/hermione/llm.py`, validates the response, and completes or fails the
   report. A missing row is a no-op, matching the session worker.
5. Keep this path independent from Chat/Agno. It must not add tools, transcript
   memory, streaming events, or a second model configuration. The existing MCP
   `answer`/`search` tools and CLI `query answer`/`query search` remain unchanged
   in v1; report creation is intentionally a local-web Intelligence workflow.

### Web plan

1. Extend `web/src/data/types.ts`, `web/src/data/client.ts`, HTTP client, mock
   client, and React Query hooks with report types and create/get/redo methods.
   Keep `IntelligenceMode` as `ask | search | chat`; make the recent-rail item
   type capable of `report` separately so existing tab code cannot accidentally
   select it as a mode.
2. In `web/src/pages/IntelligencePage.tsx`, show Generate report beside the
   existing Ask session controls only when that Ask session is ready. It starts
   the report request, writes `report=<id>` to the route, and polls the report
   until terminal status using the same cache/invalidation conventions as
   `useIntelligenceSession`.
3. Add a focused `SynthesisReport` component rather than overloading
   `AskResult`. Render title, a clearly labelled executive summary, ordered
   sections, source-ID citation buttons on each summary/section, and the shared
   evidence panel. Clicking a citation uses the existing `requestCitationJump`,
   selection, and detail-pane flow; its anchor comes from that report source’s
   stored chunk metadata.
4. Add only the two approved report actions: Copy link and Download Markdown.
   Use the existing clipboard-feedback pattern and an object URL/download for
   Markdown. The exported Markdown must include section citation labels and a
   deduplicated source list with document title and local intelligence link.
5. Preserve responsive and accessible behavior: semantic `article`, heading
   hierarchy, labelled evidence `aside`, keyboard-operable citation/action
   buttons, visible focus, `aria-live` status for generation/copy/failure, and
   no color-only status or citation meaning. The mobile source panel must have
   the same evidence/order as the desktop side panel.

### Validation and rollout plan

Backend coverage:

- Migration/model constraints, additive upgrade, report/session linkage, recent
  ordering, and no change to Ask/Search/Chat constraints.
- Service/route cases for ready Ask creation, duplicate create, invalid source
  mode/status, polling, retry, and report rows in recent history.
- Worker tests with mocked retrieval and structured LLM for scope forwarding,
  fixed evidence caps, successful cited result, empty evidence without LLM,
  provider exception, malformed/unknown citation ID, and retry transition.
- Query tests proving the report worker uses the same scoped hybrid retrieval
  semantics as Ask/Search and retains chunk anchors in persisted sources.

Web coverage:

- Type/client/mock/hook tests for report routes, report recents, and report
  status polling.
- `IntelligencePage` tests for ready-Ask entry, route restoration, no action on
  Search/Chat, progress/failure/retry, Back to Ask, and unchanged tab behavior.
- `SynthesisReport` tests for citation selection, empty evidence, accessible
  labels, narrow/wide source-panel placement, Copy link failure, and deterministic
  Markdown export content.

End-to-end coverage:

- Extend the existing `task e2e` fake OpenAI-compatible server with an explicit
  structured-report fixture keyed to the already seeded Apollo corpus. It must
  return deterministic section/source IDs and never fabricate images or metrics.
- Extend `web/e2e/hermione.spec.ts` after the existing Ask/citation path:
  generate a report, poll its real worker status, assert its title and cited
  sections, click an evidence source to verify the existing detail/citation jump,
  reload the report URL, and reopen it from Recent Intelligence.
- Keep local-model verification manual and opt-in: run one report against the
  configured local Ollama stack only when available, recording model/latency as
  a smoke observation rather than an assertion. The deterministic fake-AI path
  remains the required CI coverage.

Run focused backend and web tests during each implementation step, then
`task check`, `npm --prefix web test`, `npm --prefix web run lint`,
`npm --prefix web run build`, and `task e2e` before declaring the phase shipped.

Roll out only after those checks pass: apply the additive migration before
starting the API/worker pair that understands report rows, then publish the web
viewer with those routes. Existing builds remain usable until the viewer is
updated because Ask/Search/Chat schemas and routes are untouched. For the
single-user local deployment, no feature flag or data backfill is needed; verify
one fresh report, a reload, and a citation jump against the migrated local stack
before marking the roadmap item shipped.

### Acceptance criteria

- Ask, Search, Chat, their URLs, current recent-history actions, and the
  ask/search session constraint remain compatible.
- A ready Ask with a scope produces one durable report whose worker retrieval
  uses that exact scope and whose history entry/reload restores the same report.
- Every rendered executive summary and substantive section has one or more
  validated, clickable chunk-anchored source references. Generated content is
  never displayed as sourced when its evidence map is missing or invalid.
- No-evidence, provider, and malformed-output outcomes are explicit and
  retryable where appropriate; no silent generic report is shown.
- The report works as one scrollable reading surface on small screens and adds,
  rather than replaces, the evidence panel on `xl` screens.
- Link copying and Markdown export are local-only and include provenance;
  implementation adds no public sharing, telemetry, generated imagery, or
  unsupported metrics.
- The deterministic real-stack e2e harness proves report generation and a
  citation jump through the actual API, worker, web client, and browser.

### Explicit non-goals and rejected alternatives

- **No fourth Synthesize mode and no Chat replacement.** The shipped durable,
  streamed Chat workflow is retained; a report is a deliberate Ask follow-up.
- **No reuse of `intelligence_sessions` or `chat_conversations`.** Their cached
  one-shot and append-only conversation semantics do not safely express report
  provenance, frozen inputs, and output validation.
- **No free-form Markdown-only report response.** Citation IDs and server-built
  evidence are required; parsing model-written citations would weaken trust.
- **No Chat/Agno runtime, tool calls, streaming, or model overrides.** Reports
  are bounded one-shot background jobs, like Ask, not conversations.
- **No generated images, pull quotes, quick-fact scores, fake source
  classifications, author identity, tags, bookmarks, PDF, or public share
  links.** These prototype flourishes either cannot be source-proven or exceed
  the smallest coherent local-first v1.
- **No MCP or CLI report command in this phase.** The report is intentionally a
  human reading surface first; expose it elsewhere only after usage validates
  the resource contract.

### Approval to proceed

The only remaining approval question is whether to implement this bounded v1,
including its additive `intelligence_reports` migration. On approval, implement
in the backend/worker → API → data seam → report viewer → deterministic e2e
order above; do not revisit the settled mode, lifecycle, provenance, export, or
testing decisions without a new product decision.
