# Developer streams: mutable items, GitHub, and Jira

## Status

Partially implemented. The mutable-item model, content-hash gating, GitHub PR
adapter, Jira issue adapter, secret-backed connector setup, and GitHub/Jira
cross-source reference extraction exist in code and tests. The extractor shipped
in `7526d4a`: it creates idempotent `references` links for resolved Jira keys in
GitHub content and GitHub references in Jira content. Broader developer-source
coverage remains open. Slack is still aspirational and is not designed here.

This plan extends `docs/architecture/personal-streams.md` (the general stream
model) and shares the ledger defined in `docs/plans/stream-triage.md`.

## The mutable-item problem

The current stream model is insert-or-skip: poll, discover items by stable
`external_id`, dedup against the ledger, skip anything already seen, ingest the
rest. RSS entries and email messages mostly fit this, because once published they
don't change.

Developer sources don't behave that way. A GitHub pull request accretes review
comments, flips between open/closed/merged, and gains labels. A Jira issue moves
through statuses, collects comments, and has fields edited. The same item is seen
again and again, and each time it may carry new content worth re-indexing. The
model needs insert-or-update, not insert-or-skip.

## Mutable-item model

### Change detection

Each polled item is classified against the ledger into one of three states:

| State | Condition | Action |
|---|---|---|
| New | `external_id` not in ledger | Ingest (insert) |
| Unchanged | seen, source version equal to recorded version | Skip |
| Changed | seen, source version differs | Re-ingest (update) |

The "source version" is the provider's own change marker: GitHub and Jira both
expose an `updated_at` timestamp per item. The ledger records it per
`(stream_id, external_id)`. A content hash backs it up (below).

### Incremental fetch

Both providers support "items updated since timestamp," so the stream cursor
stores a high-water `updated_at`. Each poll requests items changed since the
cursor, which returns new and changed items together. This is the GitHub/Jira
analog of the RSS ETag and the IMAP UID cursor.

### What an update does to the document

One document per item, identified by `(stream_id, external_id)`, kept stable
across updates. An update re-runs the pipeline on the new content, replaces the
document's derived rows (chunks, summary, entities, links), and bumps
`updated_at`. The document id does not change, so anything already pointing at it
stays valid.

Replace-in-place is the chosen model. Versioned history (keeping every past state)
and append (treating each update as a new item) are both rejected for now: the
first is storage-heavy and unneeded for a single user, the second duplicates
items. The ingest path gains an upsert mode that, given an existing
`document_id`, clears derived rows and re-runs enrichment.

### Cost control: gate re-enrichment on real change

Re-enriching on every poll is expensive, and enrichment runs against the
serialized local LLM. Two gates keep cost down:

- **Content hash over meaningful fields.** Hash the normalized content (title,
  body, folded comments, state) and store it in the ledger. If `updated_at` moved
  but the hash didn't, skip re-enrichment. Cosmetic churn (a label added, an
  assignee changed) doesn't trigger embedding.
- **Metadata-only updates.** A change that touches only `source_meta` fields (Jira
  status, GitHub labels) updates those fields directly, with no LLM call. Only a
  change to the hashed content re-runs the pipeline.

This reuses the triage idea: a cheap deterministic check decides whether an update
is content-bearing before spending the expensive stage.

### Composite items

A PR or issue is an aggregate: a description plus comments, reviews, and state.
The model folds these into a single document whose normalized content concatenates
the description and comments with structure preserved. "Tell me about PR #123"
then resolves to one unit, and a new comment is just a content change that
re-materializes the document. One-document-per-comment is rejected as too granular
for now; it explodes item counts and dissolves the PR as a unit.

### Ledger additions

The triage ledger already keys on `(stream_id, external_id)` with a disposition
and `document_id`. Mutable items extend it with:

| Field | Purpose |
|---|---|
| `source_version` | Provider `updated_at` / etag, for change detection |
| `content_hash` | Hash of meaningful content, to gate re-enrichment |
| `last_ingested_at` | When the document was last (re)built |

## GitHub

### Scope

Per-stream config selects a repo, a set of repos, or an org, and which item kinds
to ingest: issues, pull requests (with review comments and review threads),
discussions, and releases. Commits default off as too noisy. READMEs and wikis
are better handled as one-shot documents than as streams.

### Auth

A fine-grained personal access token (or a GitHub App) stored in the OS keyring,
referenced by `secret_ref`, exactly as the email credential model works. Nothing
secret in Postgres.

### Fetch

GraphQL is preferred over REST: it fetches an issue or PR together with its
comments in one query, which suits the folded-document model and reduces calls
against the authenticated rate limit. Incremental fetch lists items with
`updated_at` after the cursor.

### Identity and mutability

`external_id` is the GraphQL node id (or a `owner/repo#number` composite with the
item type). PRs and issues are the canonical mutable items: `updated_at` drives
detection, and the content hash over title, body, folded comments, and state
gates re-enrichment so label and assignee churn doesn't re-embed.

### Metadata

Into `source_meta`: repo, number, author, state (open/closed/merged), labels,
assignees, milestone, created/updated timestamps, url, and referenced issues/PRs.

### Triage

Mostly admit-by-default; this is durable knowledge, not high-noise. The one useful
deterministic rule is dropping bot chatter (for example Dependabot comment noise)
via the triage rules in `streams.config`. Triage load is far lighter than Slack.

## Jira

### Scope

Per-stream config holds a project and a JQL filter. The item is an issue with its
description, comments, and optionally its changelog. JQL itself does first-pass
filtering (exclude sub-tasks, scope to a project), so less triage is needed.

### Auth

Jira Cloud uses an account email plus an API token (basic auth); the token lives
in the keyring via `secret_ref`. OAuth is out of scope, consistent with the email
decision.

### Fetch

REST v3 search by JQL, with `updated >= <cursor>` ordered by `updated`, expanding
comments (and changelog if used). The cursor stores the high-water `updated`.

### Identity and mutability

`external_id` is the issue key (for example `ABC-123`): stable, human-meaningful,
and the same token used in cross-source links. Mutability works as for GitHub:
`updated` drives detection, content hash over summary, description, comments, and
status gates re-enrichment.

### Metadata

Into `source_meta`: project, key, issue type, status, priority, assignee,
reporter, labels, components, sprint, parent/epic, created/updated timestamps,
url, and issue links.

## Cross-source links (the payoff)

GitHub and Jira reference each other constantly: Jira keys appear in branch names,
PR titles, and commit messages (`ABC-123`), and PR links appear in Jira's dev
panel. Extracting these references produces typed links between the GitHub
document and the Jira document, on top of the shared-entity links the pipeline
already computes. This is the chain that makes both worth ingesting together: a
ticket connects to the PR that closed it, which connects to the design doc and the
discussion behind it.

A reference-extraction step (recognizing `ABC-123` and `owner/repo#123` patterns)
feeds the existing link machinery. It runs after both sides exist, so links
resolve as the second side is ingested.

## Build order

1. Extend the ledger with `source_version`, `content_hash`, `last_ingested_at`;
   add the upsert/replace-in-place ingest path (clear derived rows, re-run
   pipeline, keep `document_id`).
2. Content-hash gating and metadata-only updates, so cosmetic changes skip the
   LLM.
3. GitHub adapter: GraphQL, folded document, `updated_at` cursor, keyring auth.
4. Jira adapter: REST + JQL, folded document, `updated` cursor, keyring auth.
5. [x] Cross-reference link extraction (`ABC-123` ↔ `owner/repo#123`), shipped
   in `7526d4a`.

Stages 1–2 are the reusable mutable-item capability; stages 3–4 are the two
sources; stage 5 is the shipped cross-source payoff.

## Out of scope

- **Webhooks / push.** GitHub and Jira can push events to an endpoint for
  near-real-time updates, but that needs an inbound listener. Polling first,
  consistent with deferring IMAP IDLE.
- **Versioned document history.** Replace-in-place only; no per-update history.
- **Commit-level and code-level ingestion.** Items are issues, PRs, discussions,
  releases, and Jira issues, not source code.

## Aspirational: Slack

Slack is high-value and high-noise, which makes it the hardest stream and the one
most dependent on triage being proven. It's recorded as an aspirational roadmap
item, not designed here. When it's taken up it will lean heavily on the triage
design (aggressive deterministic gating plus classification) and on the
mutable-item model (threads and messages get edited and accrue replies). It
should follow GitHub and Jira, once triage has been exercised on lower-stakes
sources.
</content>
