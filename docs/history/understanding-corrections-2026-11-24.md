# Correctable document understanding

2026-11-24. The user authorized continuing the reviewed pilot plan without
stopping for routine implementation choices. Phase 2 is implemented, merged into local main and installed in the walkthrough;
Hermione was relaunched successfully.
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
  below. TypeScript and lint checks run as part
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


## Installed build

Source **a98cfa5** is merged into local main. The earlier quality slice **881f750**
is included. The frozen-source full suite passed **1,016 tests with 4 skips**;
**85 focused tests** passed after the final first-open category-projection change.
Frontend: **258 tests**, TypeScript and production build passed; lint has only the
two preexisting warnings. No inference was needed for correction verification.

- Backend arm64 image: `2e87132f87eb7b833d1ddb08d6b134ebef4ab37b267fd1f31620e1320f3407df`.
- Web arm64 image: `3dd9724ee59d85b274bf05c8f4ac9e2363e507abbdedccf039e4dbc2934ad634`.
- Schema: `e1a4b7c0d3f6`; ordered migration and API/worker/web start passed.
- Liveness, readiness, bootstrap and served web returned 200. The served asset
  identifies the verified web build. The desktop executable hash matches the
  verified offline Tauri build and its deep signature check passes after relaunch.
- The backend refresh reuses the previously verified dependencies; it is a local
  source-layer build, not a clean released artifact. Podman's native builder used
  cached images without pulls/dependency installation after an unrelated active
  BuildKit driver attempted remote metadata resolution.
- Operator configuration/key unchanged; active work drained before shutdown.
  A private 7,600,257-byte database dump and previous configuration/app bundle are
  retained in the walkthrough's dated build-backup directory. No volume was reset.
- The temporary API/browser and disposable test database container were removed.
  The normal walkthrough services and desktop app remain running. No new backfill
  was started. No GitHub push/publication or hosted/private-data disclosure occurred.

A private installation receipt and synthetic verification artifacts are retained
under Hermione's Application Support directory. All-class-negative and child-move
flows were verified through the real isolated API at 1440 and 360 pixels with no
browser errors. The desktop's particular native-window interaction has not been
separately user-certified.
