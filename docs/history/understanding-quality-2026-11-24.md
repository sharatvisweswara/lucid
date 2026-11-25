# Understanding quality: first implementation slice

Date: 2026-11-24. Status: **implemented and locally verified in source; not
installed into the walkthrough containers/app**. The user approved proceeding
with the [plan's first slice](../plans/generic-knowledge-supervised-pilot.md).
Persistent corrections, association builders/review, Teller and Privacy remain
later work. The completed 105-document backfill was not rerun or modified.

## Result and implementation

- Structured scalar substrings now carry exact Unicode offsets and escaped JSON
  pointers. Email adapters record RFC 2047 decoding explicitly. Body links and
  retained originals remain intact; URL-only values and partial identifiers
  cannot supply field support. Support inside a field is not identity proof.
- Static class registrations select extraction instructions and validators;
  shared evaluation and summarization dispatch through those registrations.
  There is no finance/provider branch in shared orchestration. Order validation
  and reservation validation use the same dispatch contract.
- Order placement time is separated from observation/header and pickup times.
  Estimates and authorization holds have separate nullable lexical fields. A
  standalone hold is rejected as an order, unspecified children are excluded,
  and amount anchors are restricted to the relevant order section when a scoped
  reference identifies it. No ISO currency is guessed from `$`.
- Unsupported or excluded information is retained in report metadata, not silently
  rewritten into a successful value. The UI shows **Details left out**, supports
  original-field highlighting, and keeps rejected objects apart from actual
  orders. No correction editor or new confirmation flow is implemented here.
- The travel-reservation definition excludes non-travel appointments. Classifier
  model/context/cutoffs stay fixed; class membership remains independent.
- Summary instructions preserve actors, conditions and per-object ownership.
  Class-registered checks reject the recognized outgoing/incoming reversal,
  conditional-registration assertion and unscoped multi-order total. Rejected
  prose is retained; output falls back to a source sentence or scope-only wording.
  `not_flagged` means these finite checks found nothing, not verified correctness.
- Entity navigation-only labels and incompatible type/role pairs are withheld.
  They are never renamed/retyped into invented graph identities. Original source
  offsets, curated identities and document-local resolution remain unchanged.

The order schema adds `estimated_total` and `authorization_hold`, with field
instructions and explicit revisions. Metadata includes per-field validation,
`excluded_fields`, `excluded_children`, `rejected_objects` and
`identity_supported`. The latter means literal identity fields have support;
`binding_verified` remains false and no cross-document match is published.
Stage fingerprints cover the new schema, validators, prompts and entity revision.
There is no new table, migration, queue, dependency or model.

## Local model evidence

Eight fresh cases ran sequentially with the installed D3 4B/8K classifier,
NuExtract3 Q4_K_M and local llama3.2:3b: six previously reviewed retained originals
and two synthetic non-email positives. No OpenRouter call, provider fetch,
core-database write or corpus reprocessing occurred. Normal host memory pressure
and no active backend work were checked before each case.

| Case | Observed result |
|---|---|
| Healthcare reminder and haircut appointment | Neither receives the travel-reservation class with the revised definition; both previously did |
| Multi-order email | Three orders instead of the prior four; the hold stays on its associated order; estimated/final amounts stay separate; header dates are not placement dates |
| Outgoing-payment and multi-order summaries | Prompt changes alone still produced wrong prose. The retained real responses exercise the registered rejection/source-fallback checks rather than being called model-quality successes |
| Ordinary shipment entities | The prompt alone still emitted a navigation promotion. The assembled entity-only rerun filters it; three remaining mentions are retained and the location's recipient/provider role is not asserted |
| Visa application | Travel only, with no invented reservation object |
| Synthetic file order and travel booking | One object each, with the expected class memberships; these are contract positives, not real travel-workload evidence |
| Additional school entity-only check | The model still labels institutions as locations/providers. Replaying the saved native responses through final consistency validation withholds three conflicting interpretations instead of publishing them; correct institution recovery remains open |

Two extra summary-only calls and two entity-only checks were used to inspect
remaining errors. A harness serializer failed after the first medical request;
that one case was repeated after fixing reporting. Per-stage checkpoints were
then enabled. Failures, raw responses, originals and replays are retained, not
replaced with a success-only selection.

Final deterministic replay of actual summary responses rejects the original
payment-direction error, a later conditional-state error and the unscoped total.
An already-correct scope-only summary remains unchanged. These checks improve
known cases; they do not certify all paraphrases, roles, templates or missing
fields. In one new shipment extraction, explicit item quantities remained null.
The institution rejection improves precision at a cost to recall. The upcoming
correction workflow and representative human review are still necessary.

Private evidence, scripts and screenshots are retained under:

`~/Library/Application Support/Hermione/Experiments/understanding-quality-2026-11-24/`

It contains the frozen input/baseline snapshot, all saved native stage responses,
initial summaries, targeted checks, final deterministic replays and verification
receipts. Personal source text/IDs and generated private prose are not committed.
No performance or accuracy percentage is inferred from this small purposive set.

## Verification

- Full backend suite: **995 passed, 4 skipped** on a uniquely labeled disposable
  Postgres/pgvector container and `hermione_quality_test`; one warning was reported.
  The walkthrough database was not a test target. Temporary migration databases
  also lived only in this disposable container.
- Frontend suite: **253 passed**; the changed panel's **14 tests** passed again
  after the final display adjustment. TypeScript and production web build passed.
- Full source/tests Ruff and changed-file formatting checks passed. Frontend lint
  has zero errors and two existing warnings. The build retains the existing
  chunk-size and Vite configuration warnings; generated icon churn was restored.
- Rendered component fixture: **1440×950 and 360×950**, using the repository's
  installed headless Chromium/Playwright because the Browser plugin is absent.
  Page identity, nonblank content, no framework overlay, error-free console,
  screenshots and interaction checks passed. Opening excluded details, source
  highlighting and separate rejected-hold inspection work without horizontal
  overflow. This is an isolated component fixture, not installed Tauri acceptance.
- Test fixture, browser and preview server were removed/stopped after validation.
  No runtime container rebuild, app restart or automatic backfill was performed.

Commands used the explicit isolated `TEST_DATABASE_URL` with `DATABASE_URL` unset,
`PYTHONPATH=src .venv/bin/pytest -q --disable-warnings`, full Ruff checks,
`npm --prefix web test`, panel-only tests, `npm --prefix web run lint`, and
`PATH="$PWD/.venv/bin:$PATH" npm --prefix web run build`. Private acceptance
scripts ran only against the fixed local model endpoints and retained snapshots.

## Next review

Review the proposed correction interaction before slice 2: independent category
edits; field changes/explicit unknown; remove/split an incorrect object and move
its children; source beside the edit; Save, Undo and an explicit optional refresh.
Same-evidence retries retain applicable user edits; changed evidence requires
renewed review. No suggested or confirmed relationship is introduced by slice 1.

Installing this source changes policy generations, so older results may display
as needing updating. Installation and any targeted retry should be coordinated;
this work does not silently repeat the completed library backfill.


Installation follow-through: this slice was included in the **a98cfa5** correction
build installed and relaunched on 2026-11-24. See the
[installed correction build](understanding-corrections-2026-11-24.md#installed-build).
The prior completed corpus backfill was not repeated.
