# Correctable document understanding

2026-11-24. The user authorized continuing the reviewed pilot plan without
stopping for routine implementation choices. Phase 2 is implemented in source;
installation verification is recorded separately after the build is settled.
This includes the preceding phase 1 quality fixes. No corpus rerun, hosted model
call, new source or automatic connection is part of this change.

## Behavior

Document understanding offers independent category edits, grouped detail edits
and name edits. Blank fields are explicit nulls. Readers can add/remove objects,
split a child into a new object, move children between parents, and correct or
remove names and their type/role. The original content remains beside the editor.
Ordinary saves do not call a model. Adding an extractable category offers an
explicit **Save and extract details** action for that category alone; classification
observations and unrelated extraction/entity/summary stages are reused.

Immutable interpretation and object revisions retain model values. Append-only
correction decisions/operations retain old/new values and idempotency keys. Undo
appends a reversal. Per-document publication locks and expected interpretation /
correction versions prevent stale forms overwriting newer edits. A failed save
keeps the local draft open and repeats the same idempotency key for the same edit.

On compatible same-source reanalysis, exact unique supported source identity can
map an edited object to its new immutable revision. Array position is never an
equivalence rule. Where mapping is missing/ambiguous, the saved class view remains
visible and the new model result is separately inspectable. Corrections from
changed source evidence or incompatible class contracts are retained for review,
not silently reapplied. An unrelated class contract does not invalidate a detail
edit. User-added names/values are explicit assertions; absent original passages
never acquire fabricated quotes or source spans.

The effective service feeds detail/API/MCP reads, entity publication and the
indexed category filter used by Library and scoped retrieval. Original source
replacement withdraws the category/name projections in the same transaction.
Deleting a document cascades its private revision/correction content. Existing
entity aliases remain curated; this change does not merge entities across sources.

Saved edits mark the dependent summary outdated and suppress its old text from
ordinary document, Inbox, Library, Search and citation reads. Explicit refresh
passes the saved categories/details separately from the original text. A changed
correction version during summarization prevents stale prose publication. The
summary generation itself is still a model judgment, not a correctness guarantee.

## Verification

- Database tests use only a new disposable tmpfs Postgres container and dedicated
  correction/migration databases, never the walkthrough database.
- Tests exercise nulls, removal/addition, undo, literal versus user-only provenance,
  same-source reordered/ambiguous retries, edits made over multiple model revisions,
  category negatives, source/schema changes, shared filters, deletion, idempotency,
  concurrent edits, API conflicts/size bounds, summary races and added-class-only work.
- The frozen-source full suite passed **1,016 backend tests (4 skipped)**;
  frontend verification passed **258 tests**. Installation identities follow
  after verification. TypeScript and lint checks run as part
  of the build. The two existing frontend lint warnings remain unrelated.
- Actual browser-to-fixture-API checks at 1440 and 360 pixels verified saved edits,
  reload, atomic child movement, all-negative categories, summary-outdated state,
  undo, model inspection and no horizontal overflow or browser errors. Browser
  plugin was unavailable; the already installed repository Playwright was used.
- Fresh/repeated migration and empty-fixture downgrade/re-upgrade were checked.
  Schema comparison excludes the preexisting unrelated `ix_documents_url` index.
- Intermediate failures remain in local verification logs: a restricted localhost
  connection attempt, a test import/harness selector correction, and an unsettled
  migration/model check before the final frozen-source run. These are not release
  acceptance results. No new model sweep or accuracy claim was made.

## Remaining pilot work

Suggested order/reservation connections, their confirmation/withdrawal lifecycle,
confirmed-only factual reads and timeline presentation remain phases 3–4. Live
Teller/Privacy enrollment and source rollout remain separate later decisions.
Nothing in the correction editor confirms cross-document facts. The existing
105-document backfill remains complete; these policy changes make explicit
analysis retries available rather than starting another backfill implicitly.
