# Supervised document connections

Hermione suggests connections between effective, source-supported objects. A
separate personal decision or an explicitly user-approved rule decision establishes
each factual connection. The shared
engine has no input-mode, provider or finance-specific branch. Stream adapters
acquire evidence; registered class validators and association builders own
semantic rules.

## Inputs and identity

`understanding/corrections.py` publishes the current effective interpretation.
`associations/indexing.py` projects eligible objects into an indexed candidate
read model. Eligibility includes the current original evidence, class policy,
class membership, extraction contract and approved document cohort. Model quotes,
generated titles and summaries are not matching evidence. User assertions retain
their distinct origin.

A builder declares its scope/reference fields, supported child details and time
roles, event field, predicate and contradictions. The initial registrations are
order correspondence and travel-reservation correspondence. Shared comparison
primitives require supported scope plus the same lexical reference, or supported
scope plus overlapping child detail and a same-role reported time when a reference
is absent. Neither price nor name alone is sufficient. Nonempty different
references do not establish identity. Scope normalizes Unicode/case/spacing;
references retain case and punctuation. Duplicate ambiguous scoped identities in
one document are withheld and counted rather than guessed by array position.

Each immutable participant retains the object revision, logical identity,
material input fingerprint, exact supported fields, origin and source anchors.
Model wording and runtime metadata do not create a new semantic pair. Material
field/source/contract changes create a new proposal version. A deliberate edit
can retain an explicit object target; reruns never map objects solely by position.

## State and concurrency

Seven relational models separate coverage, indexed observations, immutable
proposals/participants, append-only decisions, current review and confirmed facts.
They do not write suggestions into `Link`, searchable source text or the named
entity graph. Source deletion cascades private payloads. No transitive grouping,
entity merge or spend aggregation follows from a confirmed pair.

Review requires the expected input hash and review version, plus an idempotency
key. Confirm, reject, defer, restore and revoke are durable decisions. Rejection
survives equivalent reruns. Deferral expires or can be undone. A material change
shows the earlier decision and requests review. Reverting to earlier inputs can
reuse an old comparison; a withdrawn confirmation is never resurrected without a
new explicit confirmation.

A short transaction advisory lock serializes pair-budget/version creation and
reviews; document locks serialize publication/withdrawal. Review takes both
participant locks in stable order. Current facts are removed in the same
transaction as a source/effective-input change. No model call runs inside these
transactions.

`refresh_associations` uses the existing Procrastinate ingest queue and admission
control. Jobs process at most 25 changed objects, 50 candidate observations per
object and ten seconds per invocation. Visible suggestions page at ten per
object, with explicit continuation; the cohort is capped at 30 documents and 50
semantic pairs. Dirty candidate state survives enqueue failure. The existing
scheduler catches up at most three eligible dirty documents per tick, excluding
cohort-cap holds. Coverage is a read projection, not another queue. Activity
records native queued/running/outcome evidence and bounded counts.

## Association permissions

`associations/policies.py` runs after comparison and before factual promotion.
Builders describe matching evidence; policies grant permission to act on it.
The evaluator is generic: a rule selects a registered builder, normalized scopes
and the supported exact-reference match kind. There is no merchant/source branch,
model probability threshold, fuzzy auto-approval or new model call.

`ASSOCIATION_POLICIES` is an explicitly configured list, empty by default. Rules
have stable IDs, labels and revisions; unknown builders, unsupported kinds,
malformed/duplicate permissions and extra code/conditions are rejected at startup.
The initial operator rule permits the order builder for Amazon.com only. It does
not expand the approved document cohort or any matching/job/pair budget.

A current, applicable exact match must have equal supported scope and reference,
with no missing comparison evidence or asserted contradiction. Ambiguous objects
are withheld upstream. Existing confirmations retain their original provenance.
A personal rejection, deferral, undo or restored review makes that semantic pair
manual, including future material versions and rule edits. A source-detail revert
can receive a fresh rule decision only when no personal veto exists; no old
confirmation is silently resurrected.

`associations/decisions.py` is the common transactional writer for personal and
rule actions. Both paths use the same global/ordered-document locks, current-input
read boundary, append-only versioning, confirmed projection and answer-cache
withdrawal. Rule decisions record origin `rule`, the complete normalized rule
snapshot, its revision and fingerprint. Current API/AI context exposes bounded
rule provenance without copying the full settings definition into every prompt.
Reader actions retain origin `user`. Rule provenance is not personal pair review.

The native matching worker applies permissions after committing bounded matching.
It scans at most the existing 50-pair pilot bound, with a ten-second policy-phase
deadline and three native attempts for transient failures. Committed decisions
are idempotent on retries. No second queue is created. Policy edits require a
backend restart and explicit bounded refresh of existing candidates; subsequent
source/effective-input publication invokes matching and permission evaluation
normally. Disabling/removing a rule stops new grants, while saved decisions keep
their audit lineage and individual undo remains available.

## One factual read boundary

`associations/reads.py` checks both participants against current effective inputs,
builder revision and cohort. Confirmed reads additionally require the current
review's exact confirm decision (personal or approved-rule origin) and a separate confirmed projection. Stale,
revoked, rejected, deferred and unreviewed proposals cannot pass that boundary.
API, fresh Ask context, MCP, chat and confirmed-neighbor expansion share it.
Existing manual/attachment/entity links retain their own provenance.

Fresh Ask receives at most three confirmed edges whose two documents are both in
retrieved scope. The context includes the predicate, source observations/anchors
and confirmation lineage. The prompt distinguishes source claims, possible
matches and saved confirmations with personal/rule lineage; reader and user mean the same person.
Confirmation establishes only that connection, not every amount, date or outcome
reported by either source. Raw text can still lead a generative model to
hypothesize a match: database filtering is not a universal language-model safety
or accuracy guarantee.

Answers carry an internal context fingerprint. A changed confirmation during
inference prevents publication. Cached Ask results citing changed participants
are invalidated, and cached reads/publication revalidate their confirmed context.
An explicit new Ask recomputes; there is no hidden background inference. Chat
must consult current tools rather than trust old conversational confirmation
claims. Suggestions remain separately reviewable.

## Presentation

Document detail shows related-document cards with both originals, observed
fields, missing evidence and contradictions. A separate Suggestions page supports
pending, rejected, deferred and confirmed work. Confirm/reject/later/undo are
individual actions; approved automatic decisions are labeled Confirmed automatically
with the matching rule and the same Undo connection action. There is no bulk
confirmation control.

Source updates list only observations joined through explicit confirmed edges.
Reported date strings retain their roles. Ordering uses the separately labeled
Added to Hermione time, without inventing precision from ambiguous source dates.
Originals open inline without losing review position. Unknown/incomplete coverage
is visible; a missing card does not establish that no counterpart exists.
