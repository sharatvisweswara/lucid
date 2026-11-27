# Correctable understanding and supervised document connections

Provider update, 2026-11-26: Teller's API withdrawal blocks its live integration.
The isolated [Plaid Sandbox spike](../history/plaid-sandbox-spike-2026-11-26.md)
passed; real-bank Trial preparation waits for the user to resolve public project
naming/repository requirements. The generic understanding/association lifecycle
remains the integration target; no new matching or confirmation policy is enabled.

Reviewed plan, updated **2026-11-25**. The user authorized continuing the approved
sequence and stopping only for actual questions. **Phases 1–4 are implemented, locally verified, merged into main and installed.**
Lucid was relaunched with backend readiness verified. The user then approved
the concrete phase-5 cohort: all 24 originals completed local analysis and ten
suggestions were generated; the user confirmed all ten current Amazon exact-order
pairs. Matching is enabled only for that cohort, with the narrow approved Amazon
exact-reference policy. Privacy/Teller source integration is now the next
priority, ahead of further email-only fuzzy experiments. See [the pilot record](../history/document-connections-pilot-2026-11-24.md). See the
[quality evidence](../history/understanding-quality-2026-11-24.md) and
[correction evidence](../history/understanding-corrections-2026-11-24.md).
This replaces the 2026-11-20 pilot sequence; engineering is not an initial cohort.
Privacy read-only implementation was subsequently authorized, verified and
installed; live connection/import and other new sources remain separately scoped.
Hosted inference remains outside authorization; automatic confirmation
is limited to the explicitly approved exact-reference policy.
Fuzzy and new financial connections still require explicit confirmation.

## What the user will get

Open a document, correct a wrong category or extracted detail, and see related
order or booking documents with the evidence explaining each suggestion. Confirm,
reject, defer or undo a connection. See the events in order without losing the
individual documents or pretending a suggestion is an established relationship.

First deliverable: **correct existing results**. Second: **a small, useful
suggested-connections experience**. Teller and Privacy follow these foundations;
they are not prerequisites for proving document-to-document connections.

The initial quality review is recorded in
[the backfill review](../history/library-backfill-review-2026-11-23.md).
Operational completion and model correctness are separate: a successful run means
the stages returned, not that every date, identity, category or summary is right.

## Settled scope

- Keep the Python/Postgres/Procrastinate server and existing web/Tauri/MCP clients.
- Keep D3 4B at **8K**, NuExtract3 Q4_K_M multi-object extraction and local
  llama3.2:3b summaries. No new model sweep, context increase or hosted fallback.
- Keep independent memberships: finance, travel, commerce.order and
  travel.reservation. Finance means money, payments, billing and financial-account
  activity. Visa/immigration belongs to travel without a visa extraction schema.
- Engineering, work, releases and a new informational/unknown class remain out.
  A document matching none of the current classes is an ordinary supported case.
- Apply the same evidence/class/extraction/review services to every input mode.
  Stream handlers acquire and normalize; registered classes and builders own
  semantic rules. No `if is_finance`, merchant-name or source-kind semantic branch
  in shared orchestration. Sender parsing belongs in the email adapter; an order
  date's meaning belongs in the order class module.
- Use retained originals and explicit structured fields. Generated summaries and
  old generated display titles are not evidence for exact values or connections.
  URL-free model views retain the original source and link rendering unchanged.
- Personal review is the default. After the first pilot the user approved all
  remaining Amazon exact-order matches and authorized a standing permission for
  supported exact Amazon order IDs. Generic configured policies can confirm that
  narrow case with distinct rule provenance; personal vetoes take precedence.
  Fuzzy matches remain suggestions. No automatic entity merge follows
  from equal names, an order match or a confirmed connection.
- Zero external users: no compatibility layer, migration of old experiment
  formats or legacy-data preservation project. Protect the user's existing
  originals and manual decisions as normal product behavior, not compatibility.

## Current foundation and gaps

| Capability | Already present | Required next |
|---|---|---|
| Original evidence | Immutable `EvidenceVersion` envelopes, structured fields, text parts, generations, source pointers | Reusable support for literal substrings inside structured fields; preserve exact lexical source and role |
| Understanding | `UnderstandingRun` with class scores, objects/children, validation metadata, stage versions, native retries | Immutable interpretation revisions: current run reports are updated in place and object array positions are not stable identities |
| Named mentions | URL-free candidates, rejection/verification, document-local identity; curated aliases/merges | Correction and validation of residual type/role mistakes; do not turn every generic category into a named product |
| UI | Categories, objects, source passages, stage retries and Activity | Correction controls, persistent effective results, related-document suggestions and review actions |
| Existing graph | Document `Link`, entity curation and related-document search expansion | Separate proposal/decision/confirmed state; existing links have no pilot confirmation lifecycle |
| Queries | Source-text hybrid retrieval and citations | Shared confirmed-relationship reads for API, Ask, MCP and later timelines; proposals cannot enter the factual relationship path |

Do not create another classifier, extractor, evidence store or background queue.
Do not encode confirmation into the existing free-text `Link.evidence` field.
Do not treat current `binding_verified: false` as association-ready evidence.

## Phase 0 — Close the backfill review

**This planning pass is complete:** all 105 runs succeeded after two summary-only
recoveries; 18 purposively selected originals were source-reviewed. Eleven
summaries use excerpts and 49 documents reached an entity candidate cap. The
linked report records these limits and separates deterministic checks from
semantic quality; representative human adjudication remains open.

**Output:** completion/coverage report and a small private source-review manifest.

1. Reconcile the frozen 105-document run against persisted current-policy results.
   Record completed, partial, failed, unavailable and resource-limited outcomes;
   distinguish a completed excerpted summary and a capped entity candidate list
   from full coverage. Keep newly captured documents outside the frozen count.
2. Inspect a deliberately varied sample: positive and negative classes, no matching
   class, multi-label, multi-object, original headers, forwarded content, missing
   IDs, unrelated articles and long documents. Use originals, not only titles or
   another model's labels. Record the selection rule and specific defects.
3. Keep samples and document identifiers private locally; put only aggregate
   counts and anonymized findings in the repository. This assistant review is
   not human-adjudicated gold or a statistically representative accuracy score.
4. Use known examples for regression development, and reserve a fresh review set
   before tuning. Do not repeatedly optimize against an already exposed test set.

**Exit:** final accounting is explicit, unresolved coverage is visible and the
following repair priorities are grounded in actual source comparisons.

## Phase 1 — Make existing results suitable for correction and matching

**Implemented, verified and installed**, 2026-11-24. Registered validation,
schema/prompt changes, source highlighting and excluded-detail inspection are
complete. Local model evidence retains the remaining summary and school-type
mistakes: finite checks reject known contradictions; they do not establish
universal model quality. See the linked implementation record above.

**Outcome:** source-backed fields keep the correct roles and grouping before
connections amplify their mistakes. No automatic rerun of the whole library.

### 1A. Evidence and role validation

Preserve the existing separation of source titles from generated display titles.
The retained-email adapter already uses the original subject; verify this for
other input modes and add regression coverage when changing anchors. A bad old
display title must not be substituted into the model view or supply a field
anchor. Re-version any changed deterministic representation without modifying
retained bytes, and preview affected documents before a targeted retry.

Extend generic anchoring to literal spans in a structured scalar, not only a
whole-scalar equality. For example, a merchant may be present inside an email
sender display name and an order reference inside its subject. Support must
identify the field and exact substring, with an explicit transformation when
MIME/header decoding is involved. Do not fabricate a body quote or silently
rewrite every unsupported value into a valid one.

Class validation must distinguish:

- Message sent/received time, order placement time, delivery estimate and actual
  completion time. Header date is observation time unless source meaning supports
  another role; it is never the default order date.
- A total for one order, an estimated total, an authorization hold, an item price
  and a payment. Preserve lexical amounts/currency and object/child ownership.
  Missing ISO currency remains unknown; `$` alone cannot establish USD.
- A timeline/progress label in boilerplate from the message's asserted current
  event; a quoted past event from a current update.
- Literal occurrence, semantic role and entity identity. Substring support alone
  does not verify that an amount/date/name belongs to a particular object.

Retain an explicit validation outcome per field/group: supported, transformed,
ambiguous, unsupported or needs correction. Unsupported identity fields cannot
become exact-match keys. Unknown source data stays null; validation cannot invent
missing IDs, dates, totals, merchant identities or child-item detail.

### 1B. Targeted interpretation repairs

Use the review examples as focused regressions, keeping models and thresholds
fixed initially:

- Restrict travel reservations to transport, accommodation and itineraries;
  healthcare appointments and haircuts are not travel bookings. Keep visa topic
  membership independent from booking extraction.
- Preserve zero/one/many actual orders and nested items. A hold associated with
  an order is not an extra order; “six others” must not become six invented items.
- Improve summaries' direction, actor, negation and conditional handling. A sent
  payment must not become money received, and “not charged” must not become paid.
  Multiple order totals must remain attached to their orders; do not relabel the
  first total as the total for the entire message. Use supported fields when
  available and source-first wording when fields are unavailable.
- Remove irrelevant promotional/footer entities and repair demonstrable type/role
  errors without provider-specific blacklists. Original subject and generated
  display title remain distinct; bad historical titles must not supply evidence.

This is bounded prompt/schema/validation work, not permission to expand finance
extraction into a bank ledger. A richer payment-event schema belongs to a later
registered class extension. Any threshold adjustment needs independent
multi-label positives/negatives and an untouched evaluation split; a blanket
higher cutoff is not the proposed fix.

**Acceptance:** regression fixtures cover these defects across at least email and
one non-email envelope; originals are unchanged, unsupported values stay visible,
other classes still run and partial stages do not hide the readable document.
Any optional real-model acceptance is sequential, local and separately accounted.

## Phase 2 — Corrections that survive reanalysis

**Implemented, verified and installed**, 2026-11-24.
The linked correction record describes immutable revisions, append-only edits,
conservative retry mapping, grouped editors, shared category reads and stale-summary
handling. The next implementation slice is suggested connections.

**Outcome:** fixing a result is easier than repeatedly retrying the same model.

In document detail, provide **Edit categories**, **Edit details**, and **Remove
incorrect item/name**. Keep the existing actions separated and the wording plain.
For grouped extraction, allow add/remove/split an object and move a child to its
correct parent. Show the relevant original passage next to the edit. Do not add
repeated AI disclaimers or exposed run/coverage jargon to the ordinary UI.

Store user decisions separately from immutable model interpretations. Corrections
can change a class membership independently, set or clear a field, remove a false
object/mention, and correct its type/role. Preserve old source/model values for
inspection. User-supplied values lacking a source passage are user assertions,
not manufactured source-supported extraction.

Precedence and reanalysis:

1. For the same evidence and compatible schema, the latest non-revoked user edit
   takes precedence in document detail, filters and matching inputs. Reanalysis
   stores a new model result without overwriting that edit.
2. A user-added class can offer **Save and extract details** for that class only;
   it must not rerun unrelated stages or start a corpus backfill implicitly.
   Removing a class excludes its objects from effective matching without erasing
   the original model report.
3. New source evidence or an incompatible schema puts affected corrections into
   needs-review; retain the edit for comparison and never reapply it by an object
   array index. An unchanged unrelated class/module revision need not invalidate
   every correction.
4. **Undo edit** appends a reversal. It does not rewrite source history. Changing
   an identity/role/amount invalidates dependent suggestions and confirmations.

Category/detail edits also mark a dependent summary outdated and offer an
explicit **Refresh summary** action using the effective corrected interpretation.
Do not leave a contradictory summary labeled current or start hidden model work
for each keystroke. All-class-negative corrections are supported without creating
a synthetic unknown category; only registered class IDs are selectable.

**Acceptance:** correction persists across reload/restart and a model retry;
category filtering and matching consume the same effective view; class additions,
explicit null, removed objects and child reassignment work; stale edits conflict
cleanly; undo restores the prior effective interpretation. User edits never
appear as model-generated evidence.

## Shared persistence and interfaces for phases 2–4

Names below are design contracts, not migrations or public APIs already shipped.
Use typed Postgres FKs and versioned JSON schemas; no external graph database.

| Proposed record/service | Contract |
|---|---|
| Interpretation revision | Immutable snapshot tied to document, evidence generation, understanding run/request/attempt, schema/stage generations and payload hash. Do not reference a mutable report as if it were immutable. |
| Object revision | Stable UUID for a particular interpreted object/mention, class/type and parent-child bindings, linked to its interpretation. Pointers address fields within that revision; cross-run equivalence must be explicit, never guessed from position. |
| Correction decision | Append-only user operation, target revision/path, expected version, value/origin, optional source support, timestamp, idempotency key and undo/supersession. |
| Effective interpretation | Shared read service combining a compatible source/model revision and applicable corrections. Exposes validation and unresolved fields to all consumers. |
| Proposal + participants | Typed predicate/version, ordered roles with real object-revision FKs, input fingerprint, positive/negative evidence, missing fields, alternatives and bounded-search coverage. Proposed links live separately from graph facts. |
| Review decision | Append-only confirm/reject/defer/revoke; expected proposal/input versions, user origin, timestamp and idempotency key. Only an explicit user action can confirm. |
| Confirmed relationship | Active projection backed by an applicable confirmation, participants and dependency versions. Can be withdrawn/needs-review, never silently reconfirmed. |
| Dependency/index projection | Indexed class/scoped-reference/candidate keys plus reverse dependencies for targeted invalidation. Index only validated effective keys; keep raw values beside normalized keys. |

Use one canonical relationship service beneath thin API/MCP adapters. One short
transaction validates expected versions, current effective inputs, cardinality
and invariants, appends a decision and updates its projection. No inference or
provider HTTP request runs inside that transaction. Unique idempotency and
semantic-proposal keys prevent duplicates under retries/concurrent clicks.

A material input change withdraws affected factual projections immediately in
the same publication transaction; background recomputation may follow. Reads also
check dependency applicability, so a delayed worker cannot expose stale confirmed
facts. Unrelated model metadata changes do not force a new user decision when
all relied-on semantics/evidence remain identical; dependency rules are explicit
and tested, not inferred from text similarity.

Deletion removes retained personal source content and invalidates dependent
objects/relations. Keep only minimal decision tombstones needed to explain a
withdrawal, without hidden copies of deleted email text. New tables' deletion
rules must be explicit; a confirmation is never justification for retaining
deleted evidence indefinitely.

## Phase 3 — Suggested order and reservation connections

**Implemented, locally verified, merged and installed 2026-11-24.** Both registrations share the bounded
engine, native queue, indexed effective-input projection and versioned proposal
lifecycle. See [the verification record](../history/document-connections-2026-11-24.md).

**Outcome:** a first useful connection between documents, without adding sources.

Register two implementations against one shared builder interface:

| Builder | Input | Output and guardrails |
|---|---|---|
| Order correspondence | Validated order objects from confirmations, shipment/delivery/cancellation messages and supporting documents | A suggestion that two source observations refer to the same merchant-scoped order; keep items, prices, event times and statuses on their own observations |
| Reservation correspondence | Validated transport/accommodation booking objects and their changes/cancellations | A suggestion that observations refer to the same provider-scoped booking; passenger/segments/dates can conflict and must remain visible |

A builder declares accepted object types, evidence requirements, candidate keys,
comparison/contradiction rules, role cardinality and output predicate. Shared code
knows none of the class/provider names. Prove registration independence with both
builders; do not re-enable engineering to demonstrate extensibility.

Candidate generation and comparison:

1. Start with validated, normalized **scoped references**. Scope and reference
   need their own source support or applicable user correction. A sender domain
   is a candidate hint, not a bank account, globally unique merchant or automatic
   confirmation of identity/authenticity.
2. Where identifiers are absent, use a bounded combination of supported provider,
   items, dates and event roles; optionally reuse source-derived retrieval as a
   candidate generator. Same amount, same name, a class match or a similar summary
   alone does not establish a relation.
3. Preserve contradictions and candidates with equal/close evidence. Return
   alternatives or no suitable match; never silently take the first result.
   Different IDs in a scoped system cannot be merged into one order. A relation
   other than identity would need a separately defined predicate.
4. Return suggestions with concrete reasons, not a probability marketed as
   confidence. Explicitly report candidate-search limits, missing scope and
   incomplete source coverage. Do not fill a queue with unsupported associations.

Proposed first resource caps: 25 changed objects per job, 50 candidate observations
per object and 10 visible suggestions per object; deterministic comparisons,
no new LLM call per pair. Caps are configurable, measured and expose continuation
state. Reuse one native worker/admission control. Resume on late-arriving evidence
without rescanning every document; periodic bounded catch-up can reconcile missed
invalidations. Suggested connections do not merge source documents or named
entities.

**Acceptance:** late arrivals, no matches, same-price purchases, reused IDs in
different scopes, duplicate observations, conflicting events and multi-order
emails behave explicitly. Both builders use the same engine. If the current
library contains no genuine travel pair, test its contract with a clearly labeled
fixture; do not invent a real match or expand capture to manufacture one.

## Phase 4 — Review, confirmed reads and a useful timeline

**Implemented, locally verified, merged and installed 2026-11-24.** Detail-first cards, Suggestions,
individual review/undo, source updates, current API/Ask/MCP/chat reads and cache
withdrawal passed the synthetic integration/browser/restore matrix. Actual local
Ask behavior and its initial terminology failure are recorded; no universal model
guarantee or private-pilot acceptance is claimed.

Add a **Related documents** card to document detail first. Show source titles,
relevant fields, original passages, matching evidence, contradictions and
alternatives. Actions: **Confirm connection**, **Not related**, **Later**.
Confirmed cards offer **Undo connection**. Open originals without losing the
review position. Add a small **Suggestions** list for unfinished reviews after
the detail flow works; keep it separate from the ordinary Inbox.

Use concise state labels: Suggested, Confirmed, Needs review. Rank determines
ordering only; no misleading percentages. Important evidence is readable inline,
not hidden behind a question-mark tooltip or a technical classification panel.
Support narrow windows, keyboard operation, loading/retry and stale-page feedback.
No preselected/bulk confirmation in the pilot.

A rejected semantic pair stays rejected across reruns and model wording changes.
Store a stable key including predicate, roles and explicit object identities;
do not use unordered document IDs for multi-object messages. Material new evidence
creates a new version showing the previous decision, not repeated nagging or an
inherited approval. Deferral hides a suggestion until its review date or a
material change. Undo withdraws the projection with a durable revocation.

The timeline initially renders **source-reported events**, each with its own
source and time role. It does not infer that a later email proves a refund,
settlement or delivery, or overwrite an earlier observation. Unknown/conflicting
event time has no fabricated chronological precision; observation time is
available as a separate fallback label.

Read rules:

- Suggestions have dedicated list/detail reads. Default Ask, graph traversal,
  related-document expansion and factual MCP relationship tools cannot consume
  them as facts, even if stored next to highly ranked search results.
- Confirmed relationship reads return confirmation lineage and both source
  anchors; revoked/stale relationships stop contributing immediately.
- Do not publish transitive pair links or merge order/booking groups automatically.
  A timeline can show an explicit confirmed path with its evidence; an unreviewed
  edge does not become confirmed because neighboring edges were accepted. Spend
  totals and inferred financial allocations remain outside this first slice.
- Raw source retrieval still works normally and can quote two documents. Do not
  claim a database filter can guarantee a generative model never hypothesizes a
  connection from raw text. The answer/tool contract must distinguish quoted
  source statements, confirmed relations and unsupported inference; test actual
  answer behavior as well as the deterministic service boundary.
- Do not copy suggestion prose into searchable factual text or a generic `Link`
  row that bypasses the new read service. Existing unrelated manual/attachment/
  entity-derived links retain their own provenance; never relabel all old links
  as pilot-confirmed. Curated entity identity is not confirmation of a transaction.

**Acceptance:** confirm/reject/defer/undo and concurrent duplicate clicks work;
stale confirmation returns a conflict; source deletion or correction withdraws
relationships; API/Ask/MCP and related search respect the same boundary. Restart,
reanalysis and backup/restore preserve applicable decisions. Disabling the pilot
stops new proposal jobs and assisted reads without breaking normal library use.

## Phase 5 — A bounded user-reviewed pilot

**Analysis and generation complete; individual user review pending.** The user
approved the frozen private 24-document cohort on 2026-11-24. All 24 current-policy
runs succeeded in 13 minutes 29 seconds, yielding ten unconfirmed reference
suggestions and no automatic decisions. Originals were preserved, memory headroom
remained 23–65% in samples, and no match work remains pending. Eight named-entity
candidate caps and one summary fallback remain explicit coverage/quality limits.
See [the pilot record](../history/document-connections-pilot-2026-11-24.md).

The cohort contains 16 examples from six new-review order-event families and
eight known development/standalone checks. Merchant templates overlap: this is
not an independent accuracy benchmark. No genuine reservation pair is assumed.
Do not widen the cohort or run another batch without a new concrete scope.

Default proposed cohort: **up to 30 current retained documents**, with up to
**50 unique suggestions**, starting with actual order correspondence. Cover
multi-object examples and unrelated/no-counterpart documents, not only easy
positive pairs. Include real reservation examples only if they exist. No live
Teller/Privacy connection, archive fetch, skipped-email body retrieval or hosted
upload is implied. Freeze the cohort after user approval and before generation.

Keep the development regressions and the fresh evaluation subset separate by
source/template/event family. Old original-email/Opus experiments are useful
background, not fresh gold. The assistant's current source review is preliminary;
the user's corrections/review supply the next explicit adjudication.

Record:

- Stage coverage and sampled field/role/grouping errors, including missed objects.
- Candidate recall on reviewed known pairs and omissions among no-suggestion
  items; proposal acceptance alone cannot measure recall.
- Confirm/reject/correct/defer counts, ambiguous/unmatched items, and review time.
- Per-document runtime, queue impact, model residency and host/VM memory pressure;
  no new per-pair inference or hidden external cost.
- Replay/concurrency/invalidation and unconfirmed-read boundary results.

Success means useful navigation with manageable review effort, durable corrections,
and no unconfirmed relationship projection exposed as factual data. It does not
mean perfect automatic matching. If few genuine pairs exist, report that limit
and stop the bounded batch; do not broaden capture or tune on manufactured pairs.

## Phase 6 — Privacy and Teller: next priority

Use the existing [finance source plan](finance-sources-and-reconciliation.md),
updated to consume this effective-claim/proposal/decision lifecycle. Teller and
Privacy live in stream adapters; provider observations become typed versioned
inputs. Registered classes/builders own monetary roles, exact amount/currency,
account-scoped identity, allocations and transfer constraints. Shared code stays
generic. Keep both transfer legs, status changes and evidence; do not double-count
Privacy activity plus its funding/bank posting as independent spending.

Privacy read-only setup, encrypted credentials, versioned observations, generic
transaction documents and bounded sync are implemented, locally verified and
installed after the approved restart; selected live-account acceptance remains open. See
[the Privacy guide](../guides/privacy-source.md). Teller setup, mTLS/enrollment,
account selection, observations and generic transaction documents are now
implemented and locally verified, then installed with approved Lucid Archive
application/certificate reuse in development mode on 2026-11-26. Backend healthy;
native app relaunched with Teller setup verified; bank enrollment/live acceptance remain open. See
[the Teller guide](../guides/teller-source.md). No CSV, duplicate email connector,
payment/card-control actions, direct Lucid Archive DB access or credential copying.
Reject/confirm/undo and confirmed-only reads are installed. Do not repeat that
foundation work or require another email-only benchmark before source adapters.
The 2026-11-25 hidden-ID experiment is diagnostic, not a natural financial match
benchmark. Start with Privacy purchase/lifecycle evidence, then Teller account
postings, then a bounded cross-source pilot using amount roles, exact currencies,
date roles and merchant/account context. Differing provider IDs are expected.
Amount/date equality alone does not confirm a relation; D3 can assess ambiguous
candidates as suggestions. The Amazon exact-reference permission does not expand
to these financial relationships.

## Implementation sequence and review checkpoints

Effort ranges are engineering estimates after approval, excluding user review,
provider enrollment and unexpected model-quality work; they are not a delivery
promise. Deliver and verify one slice before expanding it.

| Slice | Proposed effort | Reviewable exit |
|---|---:|---|
| 0. Backfill accounting and sample | This planning pass | Coverage report and explicit evidence limitations |
| 1A–1B. Evidence/role/group/summary repairs | Implemented 2026-11-24 | Full deterministic checks, local-model comparisons and responsive component checks pass; limits recorded; installed with phase 2 |
| 2. Immutable interpretations and corrections | Implemented/installed 2026-11-24 | Edit → retry → reload/undo works through shared API/UI |
| 3. Builder registry and two types | Implemented/installed 2026-11-24 | Bounded, versioned suggestions; empty/ambiguous cases retained |
| 4. Review, read boundary and timeline | Implemented/installed 2026-11-24 | Correction/confirm/reject/undo and API/Ask/MCP boundary verified |
| 5. Supervised cohort | Local run complete; ten current pairs user-confirmed | Narrow Amazon policy installed; unmatched/quality review remains possible without blocking provider work |
| 6. Privacy/Teller | Privacy installed; Teller installed and relaunched with approved application/certificate reuse in development mode | Bank enrollment/live acceptance, then reviewed cross-source pilot |

The user authorized continuing without stopping for routine questions. Phases 1–4
are installed and verified; the approved phase-5 run and ten confirmations are
complete. Phase 6 is next. New financial and fuzzy associations remain review-first;
deployment/private-release credentials do not block offline source work. Provider
enrollment and the scope of live financial-data access remain separately open.

Proposed implementation touchpoints: `understanding/validation.py`,
`understanding/evaluate.py`, `understanding/registry.py` and class modules for
slice 1; shared revision/correction services, `models/knowledge.py`, migrations,
`api/routers/documents.py` and the typed web data seam/`UnderstandingPanel.tsx`
for slice 2; a new `associations/` service/registry and native tasks for slice 3;
document-detail/Suggestions views plus `query/service.py`, graph link consumers,
`mcp/server.py` and thin API adapters for slice 4. Names are provisional and
routes must follow existing error/version contracts. Each slice includes focused
service/database tests; UI slices require actual rendered interaction checks.
Test fixtures use an isolated explicitly named database, never the walkthrough
corpus. Model-quality checks and deterministic contract tests are reported
separately. Documentation-only planning does not require rerunning model suites.

## Risks and how the plan contains them

| Risk | Response |
|---|---|
| A supported string has the wrong meaning | Separate occurrence, field role and object binding; corrections before matching |
| Current reports overwrite target objects | Immutable interpretation/object revisions; version-checked writes, never array-index identity across runs |
| Repeated wrong suggestions create work | Durable rejection, bounded candidates and clear missing/ambiguous states |
| Confirmation outlives changed evidence | Reverse dependencies, transactional withdrawal and applicability checks at read time |
| Review becomes more work than searching | Detail-first UI, 30-document/50-suggestion pilot, measure actions/time and no-suggestion cases |
| Confirmed relations leak through legacy links | Separate storage/read service; audit graph/search/Ask/MCP consumers before enablement |
| Long-input success is mistaken for exhaustive understanding | Separate scanned text, candidate caps, unsupported fields and excerpted summaries in audit |
| Current corpus is narrow | No quality percentage extrapolated from one mailbox/template; fixture coverage distinguished from genuine pairs |
| Heavy models affect normal use or VM stability | Keep existing sequential runtime and budgets; monitor host plus VM; no per-pair model calls |
| Generic engine turns into a finance workflow | Two builder registrations, thin adapters and explicit ownership/contract tests |

## Next review

Use the refreshed [source plan](finance-sources-and-reconciliation.md) for the next
execution slices: Privacy read-only activity, Teller accounts/postings and then
natural cross-source suggestions. Keep acquisition in stream handlers and reuse
generic extraction, builders, decisions and review. Establish live account/history
scope and enrollment material before importing financial data. No expansion of
the 24-document cohort or hosted disclosure is implied by this priority update.

Background: [generic extraction/association research](../future/generic-knowledge-extraction-and-association.md),
[installed understanding architecture](../architecture/document-understanding.md)
and [original-email extraction evaluation](../future/original-email-extraction-rerun-2026-11-22.md).
These support the design; historical synthetic/reference-model results do not
certify today's library or authorize another personal-data upload.


## Follow-up — Approved exact-reference permissions

After the initial run, the user personally confirmed five suggestions and explicitly
authorized confirmation of the remaining five Amazon order-ID pairs. All ten
current suggestions are confirmed with personal lineage. The user then approved
building the separate association-policy layer described in
[the architecture](../architecture/document-connections.md). The initial rule is
Amazon.com + the order builder + supported exact order ID, within the same approved
cohort and caps. Similarity, ambiguity/contradictions and personal vetoes stay
manual. Rule decisions have separate provenance and undo. This supersedes the
original blanket per-pair-review requirement only for approved configured rules.


The policy follow-up is now merged and installed as `0efc292`. Only the approved
Amazon.com exact-order rule is enabled for the existing 24 IDs; no reanalysis or
cohort expansion occurred. The ten existing personal approvals were preserved,
with no retroactive automatic relabeling. See the
[implementation/installation record](../history/association-policies-2026-11-24.md).
