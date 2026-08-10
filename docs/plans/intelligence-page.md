# Intelligence Page — Implementation Plan

## Status

Partially implemented. The mode switcher, Ask answer + Foundational Sources
card, Search results list, Chat thread, Recent Intelligence history rail,
history persistence/API, richer search result cards, scoped queries, and
resume/re-run actions are working. Remaining work is the synthesized report
view.

Reference prototypes: `local/intelligence_unified_ask_mode/`, `local/intelligence_search_mode_results/`, `local/intelligence_history_left_nav/`.

---

## What's done

- Mode tabs (Ask / Search / Chat) with shared query input
- Ask mode: RAG answer rendered as markdown + Foundational Sources card grid (document-level, shows `summary`)
- Search mode: result list with keyword highlighting, source icon, match score
- Search mode: paginated richer result cards with count, latency, metadata
- Chat mode: threaded messages with per-message citation list
- Recent Intelligence history rail
- `GET /api/intelligence/recent`
- Ask/search session persistence and chat conversation rows in recent history
- `POST /api/search` pagination (`limit`, `offset`) plus `total_count` and
  `search_latency_ms`
- Ask answer Markdown copy with linked citation list and clipboard failure feedback
- Recent Ask/Search actions for one-click re-run and continuation as chat

---

## Remaining work

### Phase 3 — Scoped queries — shipped

Ask and Search must be able to run over the document set currently being
explored, without changing the default corpus-wide behavior. Scope uses the
existing `LibraryFilters` vocabulary: entity, stream, source/origin, and
created-date bounds. The Intelligence page exposes the active scope as a
visible, removable control and accepts scope from Library and entity contexts.

Implementation sequence:

1. Carry a typed optional filter scope through the web data client, API request
   models, persisted Intelligence sessions, worker, and retrieval service.
   Session reuse must distinguish scopes, and redo/pagination must retain it.
2. Apply the scope to both vector and full-text candidate queries, including
   entity association, stream identity, and inclusive date bounds; retain
   unscoped search/answer behavior unchanged.
3. Add scoped-entry actions from Library and entity pages and a clear scope
   indicator/control on Intelligence. Cover the backend constraints and typed
   web-client calls, then run focused backend/web validation and the web build.

Shipped on 2026-08-03 with persisted session scopes, scoped hybrid retrieval,
and Library/entity entry actions. Validation: focused backend tests, backend
lint, focused web tests, web lint, and production build passed.

### Phase 1 — Recent Intelligence history rail — shipped

Both prototypes show a history list as a secondary column inside the Intelligence page (not the global nav). The `intelligence_search_mode_results` prototype renders it most clearly: a scrollable center column with one card per past session, each card showing:

- Mode icon + uppercase mode label ("Current Search", "Conversation", "Doc Synthesis")
- Query title
- One-line preview snippet
- Relative timestamp
- Active item gets a left-border accent and highlighted background

The `intelligence_unified_ask_mode` prototype shows a narrower version of the same list tucked into the left rail above the query input.

Shipped across the June 11 intelligence-history commits and later chat commits:
`intelligence_sessions`, `GET /api/intelligence/recent`, the
`RecentIntelligenceRail`, ask/search history persistence, and chat rows in recent
history all exist. One-click "Ask again" and "Continue as chat" actions shipped
on 2026-08-10 with focused interaction coverage and preserved session scope.

---

### Phase 2 — Richer search result cards — shipped

The `intelligence_search_mode_results` prototype shows more metadata per result than the current implementation:

- Document-type icon with a coloured background (PDF → red-tinted, article → primary-tinted, URL → secondary-tinted) — this is distinct from the plain `SourceIcon` used now
- Result count header with search latency: `"32 Results Found • Search latency: 142ms"`
- Metadata row below snippet: relevance badge ("High Semantic Match"), source classification ("Internal Official", "Web Archive", "Academic Paper"), file size
- "Load 20 More" pagination button at the bottom

Shipped on 2026-07-30:

- `POST /api/search` now accepts `limit` and `offset`
- The search response shape now includes `results`, `total_count`, `limit`,
  `offset`, and `search_latency_ms`
- Search sessions persist that richer payload and the frontend reuses it for the
  first page
- `SearchResults` now shows the result-count + latency header, coloured
  document-type icon treatment, score-derived relevance badges, source
  classification labels, and a `Load more` button backed by the paginated API
- Regression coverage added across backend route/worker/query tests and frontend
  card rendering tests

---

### Phase 3 — Synthesized report view

The `intelligence_history_left_nav` prototype shows a full-page "Intelligence Report" — a generated long-form article synthesized from corpus sources. This is a distinct surface from the Ask answer card. It includes:

- Report header: title, date, read-time estimate, author label ("Intelligence AI-7")
- Pull-quote block with left-border accent
- Article body with section headings, bullet lists, inline figures (image with caption)
- Executive Summary callout box with a "Download Full Report" action
- Footer: topic tags, bookmark / share / more-options actions
- Right side panel (visible at xl breakpoint): Quick Facts (scored metrics), Source Documents list (clickable file references)

This is the most ambitious surface. It requires:

**Backend work:**
- A new "synthesize" mode (the search prototype shows "Summarize" as the third tab, not "Chat") or a dedicated endpoint `POST /api/intelligence/synthesize`
- Takes a query, retrieves top-N documents, runs a long-form generation prompt producing a structured report (title, sections, pull-quote, executive summary)
- Persists the report as an intelligence session so it appears in the history rail
- Extracts source document references for the side panel

**Frontend work:**
- Add "Synthesize" as a fourth mode (or replace Chat — the prototypes are inconsistent here; resolve before building)
- `SynthesisResult` component rendering the structured report response
- Right side panel with source document list (reuses `CitedChunk` / `DocumentSource` shape)
- Bookmark and share actions (share = copy link to the session URL)
- Read-time estimate derived from word count

---

## Open questions

1. **Mode set**: the `intelligence_unified_ask_mode` prototype has Ask / Search / Chat; the `intelligence_search_mode_results` prototype has Ask / Search / Summarize. Decide whether Synthesize replaces Chat or is added as a fourth mode before building Phase 3.

2. **History persistence granularity**: Chat sessions accumulate multiple turns. Should each turn update the session preview, or should a chat session be treated as one history entry from first message onward?

3. **Layout**: the three-pane split (history rail + content) is only shown in the `intelligence_search_mode_results` prototype. The `intelligence_unified_ask_mode` prototype folds history into the left nav. Confirm which layout to build — the three-pane version requires restructuring `IntelligencePage` to not rely on `AppShell`'s standard content slot.

4. **`scrollToChunkId` / `search.chunk`**: this URL param and the `scrollToChunkId` prop on `AppShell` are now vestigial (we no longer have chunk-level citations). Remove them as part of Phase 1 cleanup.
