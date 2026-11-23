# Supervised pilot: generic extraction and confirmed associations

Date: 2026-11-20. Status: **planned, not implemented or enabled**.
The user approved planning a supervised pilot: keep extraction/associations
generic, show fuzzy matches as suggestions, and require confirmation before
treating relationships as facts. No new inference, core implementation, source
connection, personal-data export or runtime restart is authorized by this doc.

**2026-11-22 scope update:** the user confirmed classification plus multi-object
extraction and class-guided summarization across all input modes, including both
structured fields and available original text. The
[document-understanding integration plan](document-understanding-integration.md)
now owns that shared foundation, approved and implemented as an opt-in feature
on 2026-11-22 with an 8K classifier context. Its local technical acceptance is
recorded separately; the local app/backend were installed and the 8K pipeline
enabled after authorization. Representative quality review remains. This
plan remains the owner of association builders, review/confirmation, corrections,
rejection, invalidation and factual-use boundaries. Do not build its older P1
evidence/extraction slice as a second pipeline. Authorized isolated original-email
experiments have completed; the product pilot is still not implemented.

## Product contract

The pilot helps the user inspect what Hermione extracted, understand why two
items may be related, and confirm or reject that relationship. Shared code must
not branch on finance, email senders or provider names to decide semantics.

**All new pilot associations require an explicit user confirmation**, including
exact-reference matches. Fuzzy scores never publish facts. A well-formed model
response, matching quote, strong reference or unanimous decider vote does not
replace this action. Automatic acceptance remains off throughout the pilot.

Extracted information starts as an attributed source claim: “this document
reports X”. It does not become an unqualified verified fact because extraction
succeeded. The confirmation view lets the user review/correct important fields
and the proposed relationship together, without requiring a separate click for
every correctly extracted field. Confirmation records what the user accepted
against specific evidence versions; it is not a guarantee of ultimate truth.

## Why this is ready for a supervised pilot

The [OpenRouter spike](../future/openrouter-knowledge-extraction-spike-2026-11-17.md)
completed held-out extraction across finance, travel and engineering. After
repairing a prompt/schema mismatch, both oracle extraction methods recovered
357/357 fields; classifier-routed extraction recovered 351/357. Strict-reference
links accepted 9 correct/0 false; scored routed links accepted 9 correct/3 false.
These are small, same-author synthetic fixtures, not production estimates.
Source-anchor labeling defects and simpler-than-real inputs limit the findings.

The evidence supports a generic implementation behind a review boundary. It does
not support silently publishing fuzzy links. This plan supersedes the research
report's broad “production NO-GO” wording for the pilot decision only. It does
not approve an automatic-association policy or reuse the now-exposed test set as
fresh held-out evidence.

## Bounded cohort and classes

Proposed initial cohort: **30 explicitly selected evidence items**, approximately
10 each from commerce/finance, travel and engineering, followed by review of the
first 50 association proposals (or all proposals if fewer). These are limits for
the initial batch, not a requirement to invent matches. Report source-item,
class-membership and scenario-family counts separately.

Use representative unstructured/redacted copies first, with independently
reviewed expected fields and related/unrelated pairs. Include unclear documents,
hard negatives and records with no counterpart. Select by merchant/template,
property/project and event family so paraphrases do not leak across tuning and
evaluation. Freeze a new evaluation subset before tuning against the rest.
The user can supply the independent review during dataset preparation; model
judgments must not masquerade as human labels.

| Class family | Example inputs | Typed facts | Proposal examples |
|---|---|---|---|
| Commerce/finance | Order email, invoice, selected provider-shaped posting or Privacy observation | Seller-scoped order reference, original amount/currency, event date/status, posting/instrument roles | Order paid by posting; Privacy activity attributed to posting; two owned-account movement legs |
| Travel | Reservation email, itinerary document, cancellation notice | Scoped booking reference, property/traveler, dates/timezone, status | Correspondence describes reservation; cancellation updates reservation |
| Engineering | Release notes, issue document, email mentioning an issue | Repository/project-scoped reference, release/version/date, status | Release includes issue; email references issue |

A hotel email can have commerce and travel memberships. An email and a document
can share a travel class. Adding engineering must require only class/schema,
extractor and builder registration plus fixtures; no shared-engine edits.
Classes are multi-label; unknown/failed/truncated is distinct from absent.

Reuse the existing email/document corpus boundary and attachment links. Do not
change Starred/Flagged capture, fetch skipped bodies or crawl archives. Teller
and Privacy remain the separately planned provider adapters; this pilot can use
selected sanitized provider-shaped records without implementing those live
connectors. CSV, another email connector and bank actions are out of scope.

## Architecture and ownership boundaries

```mermaid
flowchart LR
    S[Stream handler: acquire and normalize] --> E[Versioned evidence]
    E --> C[Generic multi-label classification]
    C --> X[Registered typed extractors]
    X --> V[Source and class validation]
    V --> P[Registered association builders]
    P --> R[Suggestion review]
    R -->|User confirms current evidence| F[Confirmed relation projection]
    R -->|Reject or defer| H[Decision history / pending suggestion]
```

| Owner | Responsibility |
|---|---|
| Stream handler | Provider auth, acquisition, source identity, cursors and deterministic normalization. No generic review/publication decisions. |
| Shared engine | Scheduling, evidence versions/anchors, classifier/extractor/builder dispatch, budgets, validation results, proposals, decisions and publication. No `if is_finance`, provider-name or source-kind semantic branches. |
| Reviewed class module | Definitions, nullable typed schemas, extraction instructions, supported input views and domain validators. Exact monetary rules live here; booking and repository rules use the same contract. |
| Association builder | Declared input/output types, blocking/index keys, evidence comparisons, competing candidates, cardinality/allocation constraints. Returns proposals; cannot directly publish or write graph facts. |
| Review/publication service | Explicit user decisions, optimistic version checks, invariant checks and atomic confirmed projections. Model/worker code has no acceptance capability. |

Start with a static, reviewed registry and a shared structured-output adapter.
No executable manifest imports, arbitrary runtime plugins, ontology auto-install,
new graph database, framework adoption or universal scored matcher. Provider
facts can be deterministically mapped to typed claims by a stream handler;
downstream services consume the common envelope.

The current integration baseline is **Tev1 0.8B classification + NuExtract3
Q4_K_M multi-object extraction**, with independently replaceable capability
adapters. The [classifier comparison](../future/decision-model-classification-comparison-2026-11-22.md)
and [cardinality spike](../future/tev-nuextract-object-cardinality-spike-2026-11-22.md)
supersede the earlier hosted-first and single-field candidate-selection sequence.
The user ended larger classifier testing and dropped LFM. Opus is an evaluation
control under an approved cohort/budget, not the automatic runtime fallback.

The selected shape represents zero, one or many objects per class and preserves
each object's child grouping. It does not establish perfect extraction or
calibrated classification. Wrong-kind references, missing fields, invalid JSON,
source anchoring and runtime contention remain explicit validation work. Use
original/deterministically derived evidence, never generated summaries as an
exact-value source. Class-guided summaries are new work in the integration plan.

Earlier [local NuExtract](../future/specialized-local-extraction-spike-2026-11-20.md),
[LFM](../future/liquid-local-extraction-comparison-2026-11-21.md),
[LFM single-field](../future/liquid-single-field-copying-spike-2026-11-21.md) and
[matched NuExtract](../future/nuextract-single-field-comparison-2026-11-21.md)
reports remain historical evidence, not competing implementation instructions.
The original association trust contract in this plan is unchanged.

## Evidence, state and persistence

Use additive Postgres models; do not retrofit factual decisions into existing
`Link.evidence` strings or discard manual decisions with document derivatives.
Implementation names below are proposed contracts, not created migrations.

| Record | Minimum contract |
|---|---|
| Evidence version | Source/document identity, immutable selected representation/hash and coverage, acquisition/representation time, field-path/page/text anchors. Distinguish original from model-cleaned text. Capture cited versions before reprocessing can replace them. |
| Class/extraction run | Registry/schema/prompt/extractor/model/provider revisions, input versions, class memberships, complete/partial/unknown/failed status, usage/cost and validation outcomes. Metadata lives outside extracted fact fields. |
| Claim revision | Typed predicate/value, original lexical value, polarity/status/effective time when known, source anchors and verification outcome. Corrected claims append revisions; source bytes are not rewritten. |
| Association proposal | Predicate and typed role arguments with real FKs, input claim/evidence versions, builder revision, positive/negative evidence, competing candidates and explicit unresolved fields. |
| Review decision | Append-only confirm/reject/revoke/correct action, user origin, timestamp, expected versions, idempotency key, reason and superseded decision. |
| Confirmed relation | Projection backed by an applicable confirmation and currently valid inputs/constraints. Active, withdrawn or needs-review; dependencies support invalidation. |

Proposals: `pending_review → confirmed | rejected`; deferred stays pending and
is hidden until the chosen review time. Input changes can make a proposal stale
or contested. States and reason codes are generic, not finance-specific.

On confirmation, one short transaction must validate the current proposal,
evidence/claim/decision generations, hard invariants and competing allocations,
append the decision and publish its projection. No DB transaction spans a model
or provider request. Duplicate clicks with the same idempotency key have one
effect; stale edits return a conflict and refresh the comparison before review.

Confirmation cannot bypass impossible constraints. Different currencies or
incompatible scopes need corrected facts or a supported typed relation, not an
“override validation” checkbox. Many-to-many/split relationships use explicit
role bindings and exact allocations; initially allow manual review of a bounded
group, not automatic subset-sum discovery. Unresolved allocations stay pending.

Reject records a durable negative relation/role choice. A rerun cannot recreate
that rejected suggestion just because model wording or rank changed. Where
evidence changes materially, show a new version and the prior rejection rather
than inheriting a rejection or approval to an unproven new identity.

Undo appends a revocation and removes the active confirmed projection. New
evidence, changed amounts/status, source deletion or changed class contracts
invalidate affected projections mechanically and show “Needs review”; they do
not silently reconfirm a replacement. Preserve review history and citeable safe
lineage under the pilot's deletion policy. Deleting selected evidence withdraws
dependent relationships and removes its retained content; do not retain hidden
personal copies indefinitely or delete unrelated corpus data.

## Review experience

Entry points: a dedicated **Suggestions** view and related-information cards in
document detail. Keep the ordinary Inbox focused on captured documents. The
user can filter pending/rejected/confirmed/needs-review, class family, relation
type and source, and inspect unmatched/unknown evidence separately.

Each review card shows:

- Both records, source titles, relevant dates and links to the original content.
- The proposed predicate in plain language, with extracted fields side by side.
- Highlighted quotes with surrounding context; label quoted/historical/negated
  assertions and derived/cleaned representations explicitly.
- “Why suggested”: matching references/fields, conflicts, missing evidence,
  alternative candidates and whether candidate search was capped/incomplete.
- A visible **Suggested — not confirmed** state for every unreviewed relation.
  Rank is ordering, not a calibrated confidence percentage. Distinguish an exact
  reference rule from a fuzzy comparison without implying either is accepted.
- **Confirm**, **Reject**, **Later**, and **Correct extracted information**.
  Correction is attributed to the user, preserves source/model claims and
  recomputes affected proposals before confirmation.

No preselected confirmation, score-based auto-accept, bulk confirm, or worker/
model-generated acceptance in the pilot. Keyboard access, clear focus, loading,
retry and stale-state feedback are required. Do not present a bare question-mark
popup as the only explanation; important evidence must be readable in the card.

The user may confirm none of the available candidates and leave an item
unmatched. A missing counterpart is not a failed import. Transfers display both
legs and ownership evidence; Privacy evidence does not create another purchase.
These presentations come from class/builder definitions using a common card.

## Retrieval, facts and enforcement

Default relationship queries, graph traversal, related-fact cards, totals and
association-aware Ask/MCP answers use **active confirmed relations only**.
Unconfirmed proposals must not influence identity merging, account reconciliation,
cash totals or derived factual relations.

Separate read surfaces expose suggestions with their state and evidence for
review. Source claims remain searchable with attribution. Asking “what might be
related?” can explicitly request a suggestion view, but those results must retain
their labels and never be presented as confirmed facts.

Enforce this in the shared service/query boundary and returned typed results,
not merely by UI hiding or an LLM system prompt. For pilot association questions,
use confirmed structured results/templates or validate each generated relational
assertion against a confirmed relation ID. A citation to two documents alone
does not substantiate a new association. Model tools cannot confirm suggestions;
MCP exposes read/review evidence only during the pilot. Explicit interactive
API/CLI user decisions share the same versioned publication service.

Existing `same-topic` similarity/reference navigation stays separate and must
not be relabeled as a pilot-confirmed factual predicate. The pilot does not
silently convert old links/entities or replace current admission/triage policy.

## Models, privacy, limits and operations

On 2026-11-21 the user requested a benchmark on actual captured email to measure
ordinary workload performance separately from synthetic stress cases. A private
local snapshot contains all 33 ready email documents present at collection time,
from 11 sender domains. It includes complete normalized text, subject, sender
domain and date, with one email address masked and no attachments or truncation.
This is a sample of Hermione-admitted mail, not the whole mailbox. New sync is
accumulating additional mail after the verified read-only fetch repair.

The prepared benchmark uses NuExtract3 and LFM locally, plus Claude Opus 5.5
through a synthetically verified OpenRouter/Bedrock route as a reference, with a
new $3 ceiling. Zero-retention routing and no-training preferences are requested;
provider fallback is disabled. The reference supplies applicability and source
evidence, not ground truth. Disagreements and a sample of agreements remain
unreviewed until source adjudication. Automatic approval review initially blocked
the upload; the user then explicitly approved the exact 33-message payload.
The [completed natural-mail comparison](../future/real-email-extraction-benchmark-2026-11-21.md)
sent those 33 inputs to the reference and ran 24 applicable order-reference
questions per local model. NuExtract matched all 15 reference-present values;
LFM matched none exactly with the frozen prompt. NuExtract agreed on four of
nine reference-null questions, disagreed on four and reached its output cap on
one. No real travel or release-version cases were present. Known recorded cloud
charges, including successful preflight, were $0.330412. This benchmark does not
enable pilot extraction or factual associations, or authorize uploading the newer
mail accumulating after the fixed snapshot.

Source-provenance correction: those 33 inputs came from `normalized_content`
after generative email cleanup, not original email bodies. The reported agreements
therefore apply only to the AI-cleaned representation. The user then authorized
the [original-text rerun](../future/original-email-extraction-rerun-2026-11-22.md),
excluding LFM. All 33 retained selected MIME bodies were deterministically
converted without AI cleanup and paired with original sender metadata. NuExtract
matched all 21 reference-present order references after one documented recovery
of a memory-interrupted request; it supplied values on two reference-null cases
and reached its output cap on the third. The reference remains unreviewed, with
no real travel or engineering cases. Preserve original evidence independently
of model rewrites and keep wrong-entity/missing-field review and confirmation
gates. The new phase cost $0.598660; cumulative known plus reserved charges were
$0.962072 against the existing $3 cap. This does not enable pilot inference or
authorize any additional input cohort.

The completed cloud spike authorized synthetic data only. Planning this pilot
does not authorize sending personal email/financial content to OpenRouter.
Before execution, show the selected input cohort, redaction and inference mode
for explicit user approval. Default first cohort is synthetic/redacted copies;
unredacted documents need a supported local path or separately approved hosted
disclosure. Turning on pilot inference never switches the app's global provider.

Proposed first-batch cap: 30 inputs, 100 new hosted calls, **$3 additional spend**,
one request at a time and bounded request/total duration. These are proposed new
limits, not reuse of the exhausted prior experiment's 576-call authorization.
Freeze model/provider capability/price policy before execution; reserve worst
case cost, keep actual and unknown costs separate, and do not refund ambiguous
charges. Allow bounded, recorded transient-error recovery without silently
changing model/provider or weakening the approved data policy.

Use existing Procrastinate queue locks, cancellation and bounded retries. Emit
Activity for classification, extraction, candidate search, proposal generation,
review outcomes, stale work and failures. Activity remains best-effort telemetry;
durable decisions and confirmed facts live in transactional records. Show partial
coverage, empty results, unknowns and failed stages honestly.

Pilot disable stops new jobs, cancels owned work and hides proposal-assisted
features; it preserves evidence/review history and does not restart or reset the
ordinary corpus. A rollback must be able to disable pilot reads/writes without
removing the original documents. Backup/restore covers new records and verifies
that confirmation/rejection history survives restart and reprocessing.

## Implementation slices and acceptance

No slice is dispatched by this plan. Implement each vertical slice with focused
checks; test isolation must use owned fixtures/databases, never the walkthrough
database. Report code/behavior proof separately from model-quality evidence.

| Slice | Deliverable | Acceptance |
|---|---|---|
| P0 — Pilot contract and cohort | Select evidence/inference mode, independently label new representative examples, finalize registry/predicate schemas and confirmation policy | Cohort and budgets reviewable before execution; finance/non-finance and unknown/multi-label cases present; no new provider or personal-data access implied |
| P1 — Shared understanding dependency | Consume the evidence versions, class runs and typed objects delivered by the document-understanding integration plan; do not create a parallel extractor | Structured and unstructured provenance, partial/empty states and version identity agree with the shared contracts; association-specific claim/review revisions preserve their lineage |
| P2 — Proposal lifecycle | Class-registered builders, bounded candidates, typed roles/constraints, proposal/rejection/dependency state | Engineering added without engine edits; fuzzy and exact rules produce suggestions only; duplicates/replays and late arrival do not publish facts or resurrect rejected pairs |
| P3 — Review and publication | Suggestions/detail cards, correction/confirm/reject/later/undo; atomic versioned decision API | Confirmed relationship appears only after explicit action; impossible confirmation blocked; stale or concurrent edits conflict safely; no bulk/model/worker confirmation |
| P4 — Read boundary and operations | Confirmed-only queries/MCP/citations, separate suggestion reads, Activity and disable/recovery | Unconfirmed relation never influences factual answer/graph/totals; revocation/invalidation removes active use; crash/restart/reprocess/restore preserve decisions; no global provider/capture change |
| P5 — Supervised batch and review | Execute approved cohort, manually review up to50 suggestions, record omissions/false matches/corrections and review effort | User can complete the real end-to-end flow; actual extraction and decision outcomes reported by domain/class; continue/adjust/stop pilot using observed usefulness, not synthetic-perfect scores |

Minimum cross-slice scenarios:

1. Two same-price orders and two charges: competing suggestions, no automatic pair.
2. A no-amount delivery notice joins an order only after review of scoped evidence.
3. A hotel email supports both commerce and travel; one extractor failing does
   not erase the other class or the original readable document.
4. A release email references an issue; same identifier in another repository is
   excluded. No provider/source-name branch is added to the engine.
5. New posting/document arrives after an unmatched item; related suggestions
   appear without a second document copy or duplicate review decision.
6. User rejects, reruns, restarts and changes model revision: rejection survives.
7. User confirms while evidence changes: stale confirmation rejected; new facts
   require review. A repeat click is idempotent.
8. User undoes a confirmation: factual queries and future derived relations stop
   using it, with history retained. Prior answer history remains labeled as-of.
9. Unsupported quote, hidden URL ID or fabricated amount: invalid claim is shown
   as unresolved/rejected, never corrected by inventing evidence.
10. Confirmed transfer/Privacy association changes or becomes contradictory:
    flag needs-review, preserve original postings and avoid double-counting.
11. Provider timeout/rate limit/budget cap: retain partial progress and safe
    resumption; no success claims for unattempted rows or extra charges.
12. Default Ask/API/MCP cannot expose proposed associations as established facts,
    even if their fuzzy score is highest or both source documents were retrieved.

## What determines success

Report extraction field accuracy/coverage, source-grounding errors, classifier
misses/unknowns, candidate recall, proposal acceptance/rejection/correction,
unmatched/ambiguous rates, review time/actions, latency and actual/reserved cost.
Separate finance/travel/engineering and source-template families. User-confirmed
labels are review outcomes, not automatically unbiased evaluation gold; audit
samples of accepted, rejected and no-suggestion cases independently where possible.

Non-negotiable pilot gates: **zero unconfirmed relationships published as facts**,
durable decisions under replay/concurrency, exact class invariants, attributable
evidence and an effective disable path. Do not set an arbitrary fuzzy-accuracy
percentage as a substitute for these guarantees. High rejection/correction burden
can make a correct review flow unhelpful; report it rather than hiding weak cases.

The pilot can proceed and improve while suggestions still make mistakes. Any
future automatic publication is a separate product decision requiring fresh
representative evidence and a specifically validated policy. This plan neither
enables it nor commits the user to a graph framework or new database.

## Dependencies and relationship to finance expansion

Read alongside [generic architecture research](../future/generic-knowledge-extraction-and-association.md)
and [finance sources/reconciliation](finance-sources-and-reconciliation.md).
The supervised generic lane precedes operational Teller/Privacy association
builders. Account/posting/allocation schemas remain typed class extensions;
provider acquisition belongs in the existing stream handler boundary.

Planning approvals are complete for this document. Implementation, cohort choice,
real-data disclosure and paid pilot execution still need a concrete reviewed
execution step. Deployment remains the active roadmap milestone; the pilot is a
planned P1 next initiative, not a silently started rollout.
