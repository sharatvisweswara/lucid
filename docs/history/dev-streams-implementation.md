## Implementation Plan: Dev Streams (GitHub + Jira)

## Status

Implemented as scoped. Stages 1-5 are represented in current code and tests:
ledger extensions, mutable reprocess-in-place support, content-hash gating,
metadata-only updates, GitHub PR polling, Jira issue polling, and secret-backed
connector setup exist. Stage 5 GitHub/Jira cross-reference link extraction
shipped in `7526d4a`, including tests for both directions, unresolved targets,
idempotency, refresh, and changed references. This document remains as the
as-built record; broader developer-stream expansion is tracked in
`docs/roadmap.md` and `docs/plans/dev-streams.md`.

Sequential build order. Each stage is committed and merged before the next.

---

## Stage 1: Ledger Extensions + Mutable-Item Ingest Path

### Database changes
**Migration:** add columns to `stream_triage_ledger`:
- `source_version` (Text, nullable) — provider `updated_at` / etag
- `content_hash` (Text, nullable, indexed) — hash of normalized body + title + state
- `last_ingested_at` (DateTime with timezone, nullable)

**Migration:** extend `StreamKind` enum with `github`, `jira`.

### Ingest path: `ingest_stream_item` → upsert mode
Rewrite `hermione.streams.service.ingest_stream_item` so it branches on whether the `(stream_id, external_id)` pair already exists:

- **New** → call `ingest_and_process` as today, then patch `stream_id`/`external_id`.
- **Existing** → call new helper `reprocess_document_from_stream(existing_doc_id, acquired)`.

`reprocess_document_from_stream` is a variant of `ingest.service.reprocess_document` that:
1. Loads the existing document by id.
2. Deletes its derived rows (chunks, summary, `DocumentEntity`, `Link` where from_document_id = doc.id).
3. Re-runs `_run_pipeline` with the new `AcquiredContent`.
4. Bumps `updated_at` but does **not** create a new document id.

Expose this through `ingest.service` so both the stream path and manual re-ingest can use it.

### Ledger updates on every poll
Every item seen in a poll must touch the ledger:
- **New** → insert ledger row with `source_version`, `content_hash`, `last_ingested_at = now()`.
- **Changed** → update existing ledger row: new `source_version`, new `content_hash`, `last_ingested_at = now()`.
- **Unchanged** → no ledger write (or update `source_version` only, depending on logging preference).

### Acceptance
- [x] Migration applies cleanly.
- [x] A document created from a stream survives `reprocess_document_from_stream`; old chunks/summary are gone, new ones exist, id stable.
- [x] Ledger rows contain `source_version`, `content_hash`, `last_ingested_at`.
- [x] No regression to RSS/email streams (they still dedup via ledger + skip).

---

## Stage 2: Content-Hash Gating + Metadata-Only Updates

### Content-hash definition
deterministic hash over the *meaningful* normalized content:
- For GitHub PRs: `title + "\n" + description + "\n" + state`
- For Jira issues: `summary + "\n" + description + "\n" + status`

Use `hashlib.sha256` on the UTF-8 bytes, store hex digest in ledger `content_hash`.

### Poll flow with gates
For each item returned by the provider:

1. Classify against ledger:
   - `external_id` not found → **New**
   - `external_id` found, `source_version` matches → **Unchanged** → skip
   - `external_id` found, `source_version` differs → candidate **Changed**

2. For candidate Changed:
   - Build the folded document (title + body + state).
   - Compute content hash.
   - If hash == ledger `content_hash` → cosmetic change only → **Metadata-only update**
   - If hash differs → **Content-bearing change**

### Metadata-only update path
Update `Document.source_meta` JSONB in place with the new provider fields (labels, assignees, status, etc.). Do **not**
- delete chunks/summary/entities
- call the LLM pipeline
- touch embeddings

Write the new `source_version` (and same `content_hash`) back to the ledger.

### Content-bearing update path
Call `reprocess_document_from_stream` (from Stage 1). Write new `source_version` + new `content_hash` to ledger.

### Acceptance
- [x] A PR whose only change is a label added updates `source_meta` but does not re-run the pipeline.
- [x] A PR whose description is edited triggers full reprocessing.
- [x] Same for Jira.
- [x] Tests mock time/clock to prove cursor and hash behavior.

---

## Stage 3: GitHub Adapter

### Stream config schema
```json
{
  "repos": ["owner/repo"],
  "item_kinds": ["pull_request"],
  "secret_ref": "hermione/github/my-token"
}
```
`repos` may be a single repo or list. `item_kinds` starts with `pull_request`; future extensibility for issues/discussions is free.

### Auth
Fine-grained personal access token stored in OS keyring via `keyring`, looked up with `secret_ref`. No token in Postgres.

### Fetch strategy: REST v3 (not GraphQL)
Given the reduced scope (title, description, author, state), GraphQL is overkill. Use REST with `httpx`:

1. **List PRs updated since cursor:**
   ```
   GET /repos/{owner}/{repo}/pulls?state=all&sort=updated&direction=asc&per_page=100&since=<cursor_timestamp>
   ```
   The `updated` sort on GitHub PRs returns PRs ordered by `updated_at` ascending.

2. **Per-PR detail:**
   The list endpoint already returns `title`, `body`, `user.login`, `state`, `updated_at`, `created_at`, `number`, `html_url`, `labels`, `assignees`, `milestone`. No extra detail call needed for our scope.

3. **Cursor:** store `updated_at` of the highest-seen PR. Next poll requests `since=<that timestamp>`.
   - GitHub REST does not natively support a `since` param on `/pulls`. Use the fact that `sort=updated&direction=asc` returns oldest-first, so walk forward from the cursor. Or filter client-side by `updated_at >= cursor`. Pagination (`link` headers) must be followed.
   - Alternative: GraphQL `search` with `updated:>` filter. REST is simpler; the client-side filter is fine for low-volume personal use.

### Folded document format
```markdown
# {title}

Author: {author}
State: {state}
URL: {url}

{description or "(no description)"}
```

`content_type` = `text/markdown` (raw text we constructed, not fetched bytes).
`raw_content` = empty bytes (or store the JSON response).
`source_meta` = repo, number, author, state, labels, assignees, milestone, created/updated timestamps, url.

### External id
`owner/repo#number` (e.g. `hermione/main#42`). Stable, human-meaningful, trivial to parse back.

### Deduplication and update flow
Same as the generic mutable-item flow from Stages 1–2:
1. Poll → list PRs.
2. For each PR, classify (new / unchanged / changed) via `(stream_id, external_id)` + `updated_at`.
3. If changed, compute content hash over folded document.
4. Hash unchanged → metadata-only update.
5. Hash changed → `reprocess_document_from_stream`.

### Error handling
- Auth failure (401/403) → `disable_stream_immediately` with reason.
- Rate limit (403 with `X-RateLimit-Remaining: 0`) → parse `X-RateLimit-Reset`, log warning, treat as transient (do not disable; the next poll will naturally wait until the rate-limit window resets because `since` hasn't advanced).
- Network timeout → `record_stream_failure`.

### Triage
Minimal: mostly admit-by-default. Allow a `drop_bots` flag in config to skip Dependabot/Renovate PRs by author login match.

### Acceptance
- [x] `StreamKind.github` added.
- [x] CLI/API can create a GitHub stream with secret-backed credentials and repo list.
- [x] Poll discovers new PRs and ingests them.
- [x] Re-polling skips unchanged PRs.
- [x] Editing a PR description triggers reprocessing; adding a label does not.
- [x] Auth failure disables stream.

---

## Stage 4: Jira Adapter

### Stream config schema
```json
{
  "server_url": "https://company.atlassian.net",
  "project": "ABC",
  "jql": "project = ABC AND type != Sub-task",
  "secret_ref": "hermione/jira/my-token"
}
```
`jql` is optional; default to `project = {project}`.

### Auth
Jira Cloud uses email + API token via HTTP Basic Auth. Token in keyring, looked up by `secret_ref`. Email stored in config (non-secret).

### Fetch strategy: REST v3 search
```
GET /rest/api/3/search?jql=project%3DABC%20AND%20updated%3E%3D%22YYYY-MM-DD%20HH:mm%22&fields=summary,description,status,priority,assignee,reporter,labels,components,created,updated,issuetype&expand=renderedFields&maxResults=100&startAt=0
```

- Cursor: `updated` timestamp of the highest-seen issue, stored in `stream.cursor["updated_since"]`.
- Each poll: `updated >= <cursor>` ordered by `updated ASC`.
- Pagination via `startAt` until `total` reached.

### Jira description handling
Jira descriptions are Atlassian Document Format (ADF) JSON. Convert ADF to plain text/markdown for the normalized content. The simplest path:
1. Use `expand=renderedFields` to request the HTML-rendered description.
2. Pass that HTML through the existing `_normalize_html` (trafilatura) to get clean markdown.
- Fallback: if `renderedFields` is unavailable, walk the ADF JSON tree and extract `text` nodes recursively.

### Folded document format
```markdown
# {key}: {summary}

Type: {issue_type}
Status: {status}
Priority: {priority}
Assignee: {assignee}
Reporter: {reporter}
URL: {server_url}/browse/{key}

{description}
```

`content_type` = `text/markdown`.
`source_meta` = project, key, issue type, status, priority, assignee, reporter, labels, components, created/updated timestamps, url.

### External id
Jira issue key, e.g. `ABC-123`. Stable and human-meaningful.

### Deduplication and update flow
Identical to GitHub: classify via `(stream_id, external_id)` + `updated`, hash-gate reprocessing.

### Error handling
Same pattern as GitHub: auth failure disables immediately, rate limits are transient, network errors increment failure count.

### Triage
Minimal admit-by-default. JQL is the first filter; no heavy deterministic rules needed.

### Acceptance
- [x] `StreamKind.jira` added.
- [x] CLI/API can create a Jira stream with server, project, JQL, and secret-backed credentials.
- [x] Poll discovers new issues, skips unchanged ones, metadata-only updates label changes.

---

## Stage 5: Cross-Reference Link Extraction

### Goal
When a document is ingested, scan its normalized content for references to other documents in the corpus. If the referenced document exists, create a `Link` row. If not, do nothing; the link is created when the second document is ingested (via the same scan).

### Patterns to extract
- Jira keys in text: `\b([A-Z][A-Z0-9]{1,9}-\d+)\b` (e.g. `ABC-123`).
- GitHub PR/issue refs: `\b([\w.-]+/[\w.-]+#\d+)\b` (e.g. `hermione/main#42`).

### Link types
| Pattern | Link type | Direction |
|---|---|---|
| Text contains `ABC-123` and this doc is a GitHub PR | `references` | GitHub PR → Jira issue |
| Text contains `hermione/main#42` and this doc is a Jira issue | `references` | Jira issue → GitHub PR |

One `Link` row per match, if and only if the target document exists.

### Implementation
Add a new non-LLM step in the pipeline, running after entity extraction (or before; order doesn't matter since it's cheap):

```python
async def extract_cross_source_links(session, document_id: uuid.UUID, text: str) -> int:
    """Scan document text for Jira/GitHub refs, create Link rows for resolved targets."""
```

1. Find all Jira keys in `text`.
2. For each key, query `Document` where `external_id = key` and `stream.kind = jira`.
3. For each match, insert `Link(from_document_id=doc.id, to_document_id=target.id, link_type="references", ...)` if not exists.
4. Repeat for GitHub refs.

This runs inside the same transaction as `_run_pipeline`, so link creation is atomic with document creation/reprocessing.

### Bi-directional link on second document
When a Jira issue mentions `hermione/main#42`, the PR may not exist yet. Later, when the PR is ingested, its description might mention `ABC-123`. At that point `extract_cross_source_links` creates the link from PR → Jira. To also create the reverse (Jira → PR):

Option A (simple): scan is one-directional only. A reference in PR description creates PR→Jira. A reference in Jira description creates Jira→PR. If both mention each other, both links exist. If only one mentions the other, only that link exists. This is sufficient.

Option B (the plan's intent): after creating a link from doc A → doc B, also check if B's content mentions A. If yes, create B→A. This is a small upsweep after ingestion completes. Overkill for now; stick with Option A.

### Acceptance
- [x] A PR whose description contains `ABC-123` creates a `references` link to the Jira document.
- [x] A Jira issue whose description contains `hermione/main#42` creates a `references` link to the PR document.
- [x] No link is created if the target document does not exist.
- [x] Re-processing a document idempotently creates missing links (does not duplicate existing ones).

---

## Schema summary of all changes

| Table / Enum | Change |
|---|---|
| `StreamKind` enum | add `github`, `jira` |
| `stream_triage_ledger` | add columns: `source_version`, `content_hash`, `last_ingested_at` |
| `links` | no schema change needed |
| `documents` | no schema change needed |
| `streams` | no schema change needed |

---

## Testing strategy

1. **Unit tests** for each adapter in isolation, using `respx` / `pytest-httpx` to mock GitHub/Jira REST responses.
2. **Integration tests** for the mutable-item flow: simulate a poll that returns the same item twice (unchanged), then a third time with new description (changed).
3. **Hash-gating tests**: assert that a label-only change triggers `source_meta` update but not chunk/summary regeneration.
4. **Cross-source link tests**: create two documents with matching external ids, assert `Link` row appears after the second is processed.

---

## Estimated effort

| Stage | Effort |
|---|---|
| 1. Ledger + upsert | ~2–3 days |
| 2. Hash gating + metadata-only | ~2 days |
| 3. GitHub adapter | ~3–4 days |
| 4. Jira adapter | ~2–3 days |
| 5. Cross-source links | ~1–2 days |
| **Total** | **~10–14 days** |
