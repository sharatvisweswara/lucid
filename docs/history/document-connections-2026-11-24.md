# Document connections: implementation and local verification

Phases 3–4 of the approved generic supervised plan are implemented. The private
pilot remains gated on approval of a concrete cohort; no personal proposal job or
new reanalysis batch was started. No new source, model download, hosted inference,
GitHub write or automatic relationship promotion occurred.

## Behavior

Two registered builders consume effective current source-supported objects through
one generic engine: order correspondence and reservation correspondence. Indexed
bounded matching produces versioned suggestions, never generic factual links.
Explicit per-pair confirmation, rejection, deferral, undo and restore use durable
append-only decisions, source/version checks and idempotency. Source corrections,
replacement or deletion withdraw inapplicable facts immediately.

The detail card and separate Suggestions page retain both source observations,
original passages, contradictions and incomplete-coverage limits. Source updates
use confirmed participants, reported date roles and a labeled observation-time
fallback. No automatic grouping/transitive edges, entity merges, allocations or
financial reconciliation is included.

API/Ask/MCP/chat and scoped confirmed-neighbor expansion share a current
confirmed-only boundary. Ask context changes are fenced during inference and
before publication/read; outdated cached answers require explicit refresh. Raw
source retrieval remains available, and model hypotheses are not a factual
relationship projection.

## Verification

All databases are task-owned disposable fixtures, separate from the walkthrough:
`hermione_connections_test`, `hermione_connections_aux_test`,
`hermione_connections_migration_test`, `hermione_connections_restore_test` in the
uniquely labeled `hermione-connections-20261124` container. Sources are four fake
notes, covering both builders, plus isolated test fixtures; no personal source is
used for these acceptance tests.

- Final backend: **1,040 passed, 4 opt-in skips**, 42.41 seconds. One existing
  Activity failure-double warning reports an unawaited mock coroutine; no failure.
  `TEST_DATABASE_URL=postgresql+psycopg://hermione:fixture@127.0.0.1:41071/hermione_connections_aux_test PYTHONPATH=src .venv/bin/python -m pytest -q`.
- Frontend: **263 tests across 47 files**, TypeScript and production bundle;
  lint has only the two existing VirtualList/Quarantine warnings. Python Ruff
  and formatting/whitespace checks pass. No root dependency changed.
- Actual SDK stdio: **six tests pass** with the newly enumerated MCP tool;
  no DB/provider calls in these protocol tests.
- Actual API/browser at **1440 and 360 pixels**: original inline, confirm/undo,
  reject/restore, defer/restore, current source updates, keyboard confirmation,
  scrolling, no horizontal overflow and no browser errors. Browser plugin was
  unavailable, so existing repository Playwright was used. A fixture without a
  persistent worker honestly showed Worker offline. Review found and fixed the
  blank detail-pane allocation, scroll container and duplicate passage rendering.
- Fresh/repeated migration to `f2b5c8d1e4a7`, metadata comparison and empty-fixture
  downgrade/re-upgrade passed; only the known preexisting unrelated
  `ix_documents_url` discrepancy is excluded.
- Real custom-format `pg_dump` / transactional `pg_restore` of the four-source
  fixture: **16 source/understanding/correction/association tables** matched row
  counts and content hashes, including immutable IDs, review history and one
  explicit confirmed projection. Actual confirmed readers and source anchors
  matched after restore. Archive: 181,710 bytes. This is same-image/schema
  restore, not a released-version upgrade or migration-failure recovery.
- D4 inert Settings helper: new typed UUID-list regression reproduced Python
  UUID JSON failure before repair; JSON-mode serialization fixes both backup
  inputs. **62 focused tests** passed, including repeated proof/environment
  roundtrips. Operator files are never executed as code.

Association regressions exercise scoped lexical references, missing/ambiguous
identity, duplicate/multi-object input, both builders, child/time fuzzy evidence,
nonmatching references, amount/name-only refusal, candidate/visible/pilot caps and
continuation, native worker/Activity, material versions, reverts, reject/defer
persistence, stale/concurrent/idempotent review, source deletion, cache fencing,
scoped retrieval and current MCP reads. No per-pair model call is needed.

## Bounded actual Ask check

The cached local `llama3.2:3b` (digest
`a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72`)
answered a synthetic order/dispatch confirmation-status question. Headroom was
62% free and the normal walkthrough had zero active jobs before this small probe.
No new model was downloaded; its default 4,096-token runtime context was retained.

Initial responses denied even an explicit saved confirmation. Capturing the
actual request (1,001 prompt tokens) ruled out context exhaustion and revealed
that the model distinguished the “current user” from “the reader.” Clarifying
that these mean the same person and that Hermione stores the reader's
confirmation repaired the observed positive case. Failed intermediate responses
are retained, not discarded as harness noise.

Final paired results: without a saved edge, “No reader-confirmed connection
exists.” With the explicit saved edge, “Yes, Hermione has a reader-confirmed
connection between these documents. The connection is confirmed by the user, and
the predicate is ‘same_order’.” Calls took 0.426 and 1.165 seconds. This is a narrow
confirmation-status behavior check, not accuracy certification, exhaustive prompt
injection coverage or a guarantee against hypotheses from ordinary source text.
The deterministic factual projection does not depend on model wording.

## Limits and next decision

The named-entity graph remains its existing independent surface; it is not an
order/booking group graph. Real reservation matching is unproven without a
retained genuine pair; both builder contracts have synthetic coverage. Desktop
native-window interaction and private user adjudication remain separate from
browser verification. No claim of a clean remote release, registry publication,
separate-host setup or new financial-provider acceptance is made.

A proposed private cohort has **24 retained originals**: 16 examples reserved for new review from six preliminary order-event families and eight known development/
standalone regressions. Some merchant templates overlap prior development, so
this is not an independent accuracy benchmark. Family hints from original titles
are selection aids, not assertions that documents match. IDs/titles stay only in
the local private manifest. After explicit approval, freeze the IDs, reanalyze
only selected policy-stale originals sequentially, generate at most 50 suggestions
and let the user adjudicate/correct/confirm. Do not broaden capture to find pairs.

Verification logs, raw synthetic model responses and private manifest are retained
locally; private document contents/identifiers are excluded from this repository.
Installation identities and running-health receipt are recorded after build.
