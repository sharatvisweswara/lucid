# User-approved association permissions

The user approved building a generic association-policy layer after reviewing
the first 24-document pilot. Five Amazon exact-order pairs were personally
confirmed in the app; the remaining five were confirmed through the ordinary
version-checked review API under the user's explicit instruction. Those ten
retain personal provenance. This follow-up adds standing permissions for future
eligible matches within the same approved cohort, without another model call.

## Implementation

`associations/policies.py` evaluates declarative rules after comparison. Rules
select a registered builder and normalized scope, with only the supported exact
scoped-reference kind. There is no vendor/source/finance branch. The installed
permission is intended to be Amazon.com, order correspondence, supported exact
order ID; missing/ambiguous identity, similarity and asserted contradictions
remain manual. The current 24-document cohort and all object/candidate/pair caps
are unchanged.

`associations/decisions.py` is the common writer used by both manual review and
policy evaluation. It preserves current-input checks, transaction/document lock
ordering, append-only versioning, idempotency, projection withdrawal and answer
cache invalidation. Policy evaluation commits matching separately, then performs
bounded permission checks with a ten-second deadline and three native attempts
for transient failure. No parallel inference, new queue or pairwise model call
is introduced.

Every automatic decision retains origin `rule`, the entire normalized rule
snapshot, ID, label, revision and fingerprint. A personal action retains origin
`user`; API, Ask, MCP and chat distinguish the two. Current context exposes
bounded rule metadata rather than duplicating full settings in prompts. The UI
shows Confirmed automatically, names the rule and offers Undo connection.

A personal rejection, deferral, undo or restored review vetoes automatic action
for that semantic pair, across retries, material versions and rule edits.
Existing confirmed decisions are not rewritten. A source-detail revert may
qualify for a new automatic decision under the standing permission, with a new
audit version; it cannot reuse an old decision's idempotency identity. Removing
or disabling a rule stops future grants; historical decisions retain lineage
and individual undo.

Configuration defaults to an empty list. Strict bounded validation rejects
unknown builders/kinds, duplicate IDs, malformed values and arbitrary extra
conditions/code. Only the operator can grant rules in this first slice; there is
no new rule editor or source/model-controlled permission endpoint.

## Verification

All fixtures are synthetic, using a task-owned labeled tmpfs Postgres container
on a separate port. The running private library was not a test database.

- Full backend: **1,065 passed, 4 opt-in skips**, 46.12 seconds. The preexisting
  Activity failure-double unawaited-mock warning remains. Focused association
  cases: **45 passed**; earlier combined policy/LLM/chat checks: **88 passed**.
- Frontend: **264 passed** across 47 files; TypeScript, Ruff and whitespace pass.
  Lint has only the two existing VirtualList/Quarantine warnings.
- SDK stdio: six tests passed in 2.122 seconds; no provider calls.
- Both registered builders demonstrate the same rule path. Tests exercise no
  permission by default, inactive/out-of-cohort/stale input, wrong scope/reference,
  source-supported conflict, fuzzy refusal, lineage, personal vetoes/restores,
  material changes, rule edits, retries, concurrent manual/policy decisions,
  forged provenance refusal, source revert and native worker Activity counts.
- Fresh/repeated migration to `a3c6d9e2f5b8`, migration of a synthetic pre-policy
  personal decision and full metadata comparison passed. The known unrelated
  `ix_documents_url` mismatch is excluded. A downgrade with rule history fails
  before DDL rather than falsely relabeling automatic actions as personal ones.
- Actual API/browser at **1440 and 360 pixels** showed distinct automatic and
  personal cards, rule label, inline originals and no horizontal overflow or
  browser errors. Keyboard Undo withdrew the automatic fact. A real native
  refresh with the rule still enabled did not reconfirm it. Browser plugin was
  unavailable; existing repository Playwright was used. The isolated fixture had
  no persistent worker, so its Worker offline header was expected.
- Same-schema synthetic custom-format dump/transactional restore checks rule
  snapshots, history and personal undo; exact receipt is retained privately.

Early logs preserve a manual-decision SQL JSON-null constraint failure, repaired
with explicit SQL NULL serialization; a conflict fixture that needed actual
asserted event roles; and a browser selector correction. The first failing
combined test process required termination after it stalled; its disposable DB
was recreated. Final suites pass after these corrections. No private-model
inference or model download was used to build/verify this permission layer.

## Installation and remaining scope

Build/install identities are appended after the frozen-source update. Enable only
the approved Amazon rule in the current cohort; no library-wide activation,
source enrollment or analysis backfill is implied. Existing manual approvals must
keep their personal origin. Rule editing currently lives in operator
configuration, with complete semantics in the guide. Other merchants, fuzzy
permissions and cohort expansion remain separate product choices.
