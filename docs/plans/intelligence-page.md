# Intelligence Page — Implementation Plan

## Status

Partially implemented. The mode switcher, Ask answer + Foundational Sources card, Search results list, and Chat thread are all working. Three major surfaces from the prototypes are not yet built: the Recent Intelligence history rail, the persistence layer behind it, and the synthesized report view.

Reference prototypes: `local/intelligence_unified_ask_mode/`, `local/intelligence_search_mode_results/`, `local/intelligence_history_left_nav/`.

---

## What's done

- Mode tabs (Ask / Search / Chat) with shared query input
- Ask mode: RAG answer rendered as markdown + Foundational Sources card grid (document-level, shows `summary`)
- Search mode: result list with keyword highlighting, source icon, match score
- Chat mode: threaded messages with per-message citation list
- `RecentIntelligenceItem` type, `useRecentIntelligence` hook, and mock fixture all exist — wired to `/api/intelligence/recent` — but that endpoint doesn't exist and no UI renders the data yet

---

## Remaining work

### Phase 1 — Recent Intelligence history rail

Both prototypes show a history list as a secondary column inside the Intelligence page (not the global nav). The `intelligence_search_mode_results` prototype renders it most clearly: a scrollable center column with one card per past session, each card showing:

- Mode icon + uppercase mode label ("Current Search", "Conversation", "Doc Synthesis")
- Query title
- One-line preview snippet
- Relative timestamp
- Active item gets a left-border accent and highlighted background

The `intelligence_unified_ask_mode` prototype shows a narrower version of the same list tucked into the left rail above the query input.

**Frontend work:**
- Add a `RecentIntelligenceRail` component that renders history items from `useRecentIntelligence()`
- Clicking an item navigates to that mode + query (`patchSearch({ mode, q: item.query })`)
- Active item (current `mode` + `submitted` match) gets the accent treatment
- Integrate into `IntelligencePage` as a fixed-width column to the left of the content area (prototype uses roughly one-third width)

**Backend work:**
- Add `GET /api/intelligence/recent` route
- Persist intelligence sessions: a new `intelligence_sessions` table (`id`, `mode`, `query`, `preview`, `created_at`, `updated_at`) or reuse existing query history if one is planned
- On each Ask/Search/Chat submission, upsert a session row; preview is the first sentence of the answer (Ask), the result count (Search), or the first assistant turn (Chat)
- Return the 20 most recent sessions ordered by `updated_at DESC`

**Migration:** new `intelligence_sessions` table.

---

### Phase 2 — Richer search result cards

The `intelligence_search_mode_results` prototype shows more metadata per result than the current implementation:

- Document-type icon with a coloured background (PDF → red-tinted, article → primary-tinted, URL → secondary-tinted) — this is distinct from the plain `SourceIcon` used now
- Result count header with search latency: `"32 Results Found • Search latency: 142ms"`
- Metadata row below snippet: relevance badge ("High Semantic Match"), source classification ("Internal Official", "Web Archive", "Academic Paper"), file size
- "Load 20 More" pagination button at the bottom

**Frontend work:**
- Update `SearchResults` to show the result-count + latency header (latency requires the API to return it, or measure client-side)
- Add coloured document-type icon treatment
- Add relevance badge derived from `score` (e.g. score ≥ 0.85 → "High Semantic Match", ≥ 0.7 → "Good Match")
- Source classification label from `source_name` / `content_type`
- Pagination: add a `limit` / `offset` or cursor to the search API and render a "Load more" button

**Backend work:**
- The search API already returns `score`; optionally also return `search_latency_ms` in the response envelope
- Add `limit` + `offset` (or cursor) parameters to `POST /api/search`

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
