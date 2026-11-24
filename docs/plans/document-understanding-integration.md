# Plan: classification, multi-object extraction and class-guided summaries

Date: 2026-11-22. **Approved; implemented and installed locally, representative quality review open.**

**2026-11-23 status:** the user subsequently selected D3 4B at 8K and explicitly
authorized the current-library backfill. All 105 frozen runs completed after two
summary-only recoveries; [the source review](../history/library-backfill-review-2026-11-23.md)
records coverage limits and quality defects. The next
[corrections/association plan](generic-knowledge-supervised-pilot.md) awaits
morning review. The original Tev/no-backfill scope below describes the initial
implementation decision, not the currently installed model or a ban on that
later authorized batch. No broader rollout or association implementation follows
automatically from technical completion.

The user confirmed the final shape: classification followed by multi-object
extraction, extended to class-guided summarization, generically across all input
modes. The user approved this plan on 2026-11-22 with an **8,192-token
classifier context**, adjustable later based on measured performance. There are
no real users: implement direct schema/API changes, without backward-compatible
formats, old-data backfills, legacy recovery or migration bridges. Source
evidence and generation checks remain necessary for correctness of newly
processed documents, not preservation of historical installations.
The [target design](../architecture/document-understanding.md) defines the
contracts; the [roadmap](../roadmap.md) tracks product status.

## Outcome and bounded scope

For every supported captured input, Hermione will preserve its source evidence,
classify it into any applicable classes, extract zero or more typed objects per
class, and summarize according to those classes. Structured fields and available
text both participate. The user can inspect what happened, see the supporting
source and retry failed stages without repeating the entire ingestion pipeline.

Current registry (personal-topic scope update, 2026-11-22): commerce orders and
travel reservations, plus broad finance/travel facets. Travel includes immigration,
visas, passports and entry-permit applications and updates, without a visa-specific
extractor. Engineering, work issues and software releases are deferred by user
request. Start with Tev1 0.8B for decisions, NuExtract3 Q4_K_M for the two object
classes, and the existing configured model for summarization. Keep these
capabilities independently replaceable. LFM and larger classifier testing are
excluded. Opus remains an evaluation control only under explicit data/budget
authorization; there is no automatic cloud fallback.

Cover existing notes/text, acquired URLs/RSS, supported parsed files, email,
GitHub, Jira and Slack. The envelope also defines the extension point for future
structured records and transcripts, without implementing new source connectors
or media acquisition. Do not expand capture rules or fetch omitted content.

Cross-document association generation/review remains in the
[supervised association pilot](generic-knowledge-supervised-pilot.md). This work
supplies versioned objects and provenance to that pilot; it does not publish
financial matches, transfer pairs or other new relationships automatically.
Existing triage admission decisions and their shadow ensemble remain separate.

## Evidence informing the plan

The [Tev → NuExtract spike](../future/tev-nuextract-object-cardinality-spike-2026-11-22.md)
confirmed that the multi-object shape can preserve several orders and their
corresponding items. It also found routing misses and reservation references
misidentified as orders, despite literal string support. Class applicability,
semantic type, object binding and provenance therefore need separate checks.

The original-email work also demonstrated that extraction from generated or
cleaned summaries loses information. Original text and structured evidence must
be first-class inputs, rather than added after an email-only model integration.
The spike does not establish finer-class thresholds, summary quality, universal
source coverage or independent human-reviewed accuracy. Those are phase exits.

## Proposed phases

Each phase is a bounded, reviewable change set with verification. Phases 1–3
provide the shared foundations; Phase 4 adds the proposed summarization behavior;
Phases 5–6 expose and validate the complete user experience. The opt-in feature remains disabled by default. Phases 1–5 are implemented and
locally verified. Phase 6 has passed bounded technical acceptance and authorized local
installation. The walkthrough pipeline is enabled; representative human quality
review and any larger evaluation cohort remain open.

| Phase | Deliverable | Depends on |
|---|---|---|
| 1. Preserve source evidence | Common envelope, immutable versions and source adapters that retain structured fields plus original text. | Approved |
| 2. Durable understanding stages | Run state, version-safe jobs, capability adapters and shared model resource admission. | 1 |
| 3. Classify and extract | Registry, independent probabilities, multi-object extraction and provenance validation. | 2 |
| 4. Summarize by class | Class profiles, mixed-class composition and source-based fallback. | Classification contract in 3; extraction is optional input |
| 5. Make results inspectable | API/MCP/UI, source anchors, Activity, status and selective retry. | 2–4 |
| 6. Validate and activate carefully | Cross-mode acceptance, reviewed local pilot, build/install checks and opt-in rollout. | 1–5 |

### Verified progress — 2026-11-22

| Phase | Current evidence and remaining limit |
|---|---|
| 1 | Common envelope, source adapters, canonical/page anchors and source generations implemented; cross-mode tests pass. No legacy conversion/backfill. |
| 2 | Atomic native jobs, generation-fenced checkpoints, selective retry, cancellation and shared model admission implemented; real isolated API/worker lifecycle passes. |
| 3 | Tev independent decisions and NuExtract nested lists implemented; real two-order/four-item and mixed travel/release examples pass structural checks. Class scores still need representative review. |
| 4 | Class-composed source summaries implemented; two real examples inspected. Long-source excerpt selection is unit-tested; broad quality comparison is still open. |
| 5 | API, read-only MCP, grouped UI, inline source highlights, Activity and stage retries verified with the real API/worker and recorded synthetic model responses. Signed Tauri bundle installed and relaunched; native rendered content inspection was unavailable, while process/bundle identity was verified. |
| 6 | Local 8K, memory recovery, migrations, regression suites and builds recorded. Authorized API/worker/web installation and desktop relaunch completed; a temporary real-model note passed and was removed. Representative quality review remains. |

See [acceptance evidence](../history/document-understanding-2026-11-22.md). The
work lists below retain the intended checks; this progress table distinguishes
implemented behavior from unexecuted broader quality/installation acceptance.

### Phase 1 — Preserve source evidence and normalize adapters

Work:

- Introduce the common source-envelope contract, immutable evidence versions and
  deterministic text-part/structured-field anchors. Separate original source
  title from generated display title; allowlist metadata for analysis.
- Adapt acquisition, normalization and ingestion entry points. Preserve notes'
  original text; keep email original selected MIME bytes and deterministic body
  text separate from model-cleaned display text. Keep file/page/table provenance.
- Preserve typed Jira/GitHub fields and distinct acquired prose/comments. For
  Slack, retain permitted original messages before generating a thread summary.
  Preserve RSS entry versus fetched article coverage. Do not imply unavailable
  attachments/comments were fetched.
- Version relevant structured-field changes as well as text changes. Stop
  treating metadata-only updates as universally irrelevant to understanding.
- Define source deletion behavior for newly captured evidence. No conversion or
  preservation of legacy records is required; development data may be reset.
  Never label generated text as original source evidence.

Likely seams: `ingest/acquire.py`, `ingest/normalize.py`, `ingest/service.py`,
`ingest/streams/*`, document models and additive migrations. API/CLI/MCP stay
thin entry adapters to the common service.

Exit checks:

- A note, email, Jira issue, GitHub PR, Slack thread, RSS/URL and supported parsed
  file each produce an inspectable envelope with correct source/part anchors.
  Format coverage follows the actual supported parser inventory, not the vision
  document's future-source list.
- Original email IDs/items remain in analysis evidence even if display cleanup
  removes them. Original text and structured issue fields survive reprocessing.
- A structured assignee/status change creates a new relevant input generation;
  unchanged body text can retain its embeddings. Generated text is never
  reconstructed into supposed original evidence.
- No capture-policy change, credential leak, skipped body fetch or hidden
  duplicate retained content outside the documented deletion policy.

### Phase 2 — Add durable stages and bounded model execution

Work:

- Add versioned classification/extraction/summary run records, typed object
  storage and parent references using Postgres with versioned JSON payloads.
  Define public outcomes before attaching model calls.
- Refactor model stages to snapshot evidence, release database transactions,
  run inference, and publish with a generation check. Use existing Procrastinate
  for stage jobs/idempotency and selective retry; do not add another queue.
- Give classification, extraction and summarization explicit capability adapters
  and independently configurable local endpoints/model pins. Prove native
  SystemOne and NuExtract template support from the deployed worker runtime.
  Preserve existing global LLM defaults and triage rubric semantics.
- Use a Tev-only **8K context override** as the approved starting configuration.
  Measure its behavior before increasing or decreasing it. Its advertised
  256K architectural capacity does not override the separate 64 KiB SystemOne
  text/schema cap in Ollama 0.40.17. Record actual input length, peak memory,
  latency, failures and quality; do not infer RAM needs from weight size or
  assume that accepting a larger context proves reliable long-input decisions.
- Coordinate resource admission across relevant workers and interactive model
  use. Bound context, output, concurrency, request/total duration and retries;
  cancel owned subprocess/HTTP work safely and record interruption states.
- Add Activity events and disable/rollback switches from the outset. API reads
  inspect durable state; Activity is visibility, not the system of record.

Likely seams: a new shared `understanding/` service package, worker tasks,
`config.py`, model transport adapters, models/migrations and Activity integration.
These names are proposals, not a mandate to reuse the triage-specific
`decisions` package as the new content classifier.

Exit checks:

- No database transaction remains open across model calls. Old work cannot
  overwrite newer source evidence, corrections or summary generations.
- Crash/retry/cancel/restart are idempotent; successful empty results, not
  attempted, unknown and failed states remain distinct. Failed enrichment does
  not prevent ordinary capture, indexing or retrieval.
- Runtime-unavailable, context overflow and memory-pressure failures are visible
  and bounded. One local job does not automatically overlap heavy extraction
  with another heavy call or unload another task's model.
- Fresh/repeated migrations and backup/restore cover the new schema on owned disposable resources. The existing general
  backup tool includes these tables; a new full restore roundtrip was not run
  for this change. Existing private runtime/data stay untouched.

### Phase 3 — Integrate multi-label classification and multi-object extraction

Work:

- Register topic facets and four initial semantic classes with definitions,
  exclusions, questions, thresholds, schemas, summary profiles and validators.
  Domain rules live in registrations; providers own deterministic source maps.
- Classify with independent scores. Persist per-class/per-window raw scores,
  cutoff and coverage; do not normalize across classes or use broad finance as
  the only gateway to order extraction. Validate the finer classes against
  representative reviewed fixtures before choosing active cutoffs. Preserve
  explicit adapter-declared types separately from classifier scores; these
  ensure typed source records still receive their applicable text extraction.
- Invoke NuExtract with `objects[]` per selected semantic class and nested
  children. Even when structured mappings already supply objects, analyze the
  available text for additional information/objects. A fully successful pass
  may contribute nothing additional.
- Combine structured support and extracted candidates only under explicit
  scoped identity/type rules. Preserve conflicting, quoted, historical and
  negated assertions. Reject malformed/duplicate-key JSON, wrong object types
  and invalid child bindings; retain diagnostics separately from admitted data.
- Track null fields, partial objects, unsupported evidence, duplicates and
  abstentions. Keep identifier strings intact and use explicit exact numeric
  conversions. Do not conflate literal occurrence with semantic correctness.

Exit checks:

- One generic orchestrator handles finance, travel and engineering through
  registry definitions. A new test class requires no source/domain branch in
  that orchestrator. A mixed document can select several classes independently.
- Controlled two-order/four-item and three-order/five-item inputs preserve every
  parent binding; repeated order sections do not create duplicates. Different
  orders with the same item name or colliding IDs in different scopes stay
  separate. A booking ID is not admitted as an order merely because it exists.
- A structured record plus prose mentioning other objects yields both sources'
  claims without duplication. An email, note and issue comment containing the
  same evidence yield equivalent semantic objects with different provenance.
- Plain prose, fully structured inputs with no extra text facts, missing fields,
  contradictory comments, long tail sections, unknown languages and one failed
  class all have honest bounded outcomes. No automatic association publication.

### Phase 4 — Add classification-guided summarization

Work:

- Replace length-only selection with registered summary profiles and a generic
  fallback. Retain short-card/abstract compatibility. Compose relevant profiles
  for mixed-class documents within one bounded document-summary budget.
- Supply original source-derived text and useful structured fields. Optionally
  include validated extracted fields with attribution; summary generation must
  not wait indefinitely for extraction or require nonempty objects.
- Preserve current provider status versus historical comment claims, and keep
  multiple orders/reservations distinct. Record selected profiles, evidence
  generation, model/prompt revision and coverage.
- Make summary-only reruns possible on profile changes, without re-fetching,
  re-embedding or destroying extracted objects/review history.

Exit checks:

- Side-by-side reviewed examples show useful differences for orders,
  reservations, releases, work issues, general prose and mixed documents.
  Critical source facts are not invented, collapsed across objects or omitted
  solely because another class is stronger.
- Short important inputs receive useful treatment. Empty/failed extraction and
  unavailable classification still allow a source-grounded generic summary.
  Summary errors do not erase the last valid summary or source content.
- Structured-only updates refresh affected summaries; card summaries contain no
  raw URLs and body links continue to work. Long-input coverage is explicit.

This is a new quality evaluation, not a capability already demonstrated by the
extraction spike. Keep the existing summarization model initially to isolate
the effect of class guidance from changing models simultaneously.

### Phase 5 — Expose inspection, provenance and selective recovery

Work:

- Add thin API/MCP contracts over shared services for classes, per-class objects,
  fields/children, evidence anchors, generation and stage outcomes. Expose typed results alongside the document and summary presentation.
- In document detail, show class labels and grouped extracted objects with source
  jumps. Put raw probabilities, coverage and model details in inspection rather
  than ordinary card text. Clearly mark extracted source claims and conflicts.
- Extend Activity with classification, extraction per class, summary and
  validation outcomes, including successful zero results and safe failure
  reasons. Add selective retry and pending/partial/stale states.
- Define how future confirmed associations consume these versioned objects.
  Keep legacy entity/link enrichment separate during shadow rollout; do not
  silently project inferred identities into factual graph/query results.

Exit checks:

- Browser and Tauri walkthroughs show mixed-class, multi-order, empty, partial
  and failed examples; source jumps land on the correct part/object evidence.
  The user can see whether work is queued, running, complete or interrupted.
- UI/API/MCP agree on object counts, child bindings and statuses. Retry only
  repeats requested work, and disable preserves ordinary library access.
- Unreviewed cross-document suggestions cannot enter factual query/graph use.
  No new relation builder or confirmation UI is smuggled into this phase; those
  belong to the dependent supervised association plan.

### Phase 6 — Validate, pilot and activate

Work:

- Start with authored cross-mode fixtures and source-adapter doubles, then a
  bounded local cohort selected for independent review. Reuse authorized retained
  experiment material where appropriate without declaring exposed examples
  fresh held-out evidence. Add real non-finance positives before claiming
  representative travel/engineering performance.
- Report routing misses, wrong-kind/unsupported fields, parent-child accuracy,
  omissions, successful empty results and summary usefulness separately. Record
  resource use and interactive contention on the current M4 server/runtime.
- Build and verify the actual backend/web/Tauri integration, migrations,
  restart/disable/recovery and source-deleted restore on disposable resources
  before installing an approved update. Publication is not a prerequisite for
  local feature development and remains under the personal/private policy.
- Activate for selected new/updated documents first. Offer explicit bounded
  reprocessing later; never automatically sweep the existing personal corpus.
  Existing development records need no conversion or preservation. Use a fresh
  development corpus if needed, never model-generated reconstruction.

Exit checks:

- Every current input adapter has the Phase 1 evidence and Phase 3/4 behavior
  coverage; a working email path alone is not an all-source release.
- User review finds the grouped extraction and differentiated summaries useful;
  disagreements, corrections and remaining limitations are documented. Quality
  comparisons use independent source review, not Opus agreement as ground truth.
- No unexpected external uploads, corpus changes, scope expansion or model
  substitution. Backups include lineage and corrections, and rollback disables
  new processing without deleting original documents.

## Risks and design responses

2026-11-23 follow-up authorized after the entity spike: the enabled pipeline now
owns URL-free original-evidence named mentions, candidate rejection/verification
and conservative identity projection. Entity-only retry, source-local identity
and source inspection are implemented and tested, with a 32-original local-model
comparison. See [implementation and results](../history/entity-pipeline-2026-11-23.md).
This supersedes the initial separate legacy-entity rollout rule for the enabled
path; the disabled-feature path remains legacy. The user subsequently authorized
installation and relaunch: the walkthrough now runs the update, including D3 4B
at 8K and the entity-scope migration. Combined merged-branch verification passed
957 backend and 250 frontend tests. No factual fuzzy associations or backfill
were run. Broader human quality review and the association pilot remain open.

| Risk | Response / validation |
|---|---|
| Broad classes route the wrong object type | Separate topic facets from semantic classes; test applicability, exclusions and wrong-entity context, not only copied strings. |
| Classifier miss prevents useful extraction or summary | Preserve probabilities/coverage; evaluate class cutoffs; generic summary fallback. Report misses explicitly rather than silently rerouting from benchmark answers. |
| Long documents exceed model context/output | Deterministic bounded windows, per-part coverage and explicit incomplete outcomes; verify parent grouping across windows before enabling that path. |
| Multiple objects are duplicated or children move between them | Scoped identities, nested output, conservative merge rules and binding-focused tests; retain ambiguous candidates. |
| Model pressure degrades the daily app | Shared admission and interactive priority, bounded retries/context, cancellation and measured M4 contention before activation. |
| Source adapters lost original evidence | Preserve it before modeling; never substitute generated summaries. No old-data recovery or backfill is required. |
| Metadata-only updates leave stale understanding | Dependency fingerprints include relevant structured fields and prose; generation-checked publication and selective invalidation. |
| More storage creates hidden personal copies | Version retention, source-linked deletion and private diagnostics; no raw body/response in Activity or public docs. |
| Class-guided summaries become verbose or misleading | Bounded composition, per-class/mixed examples and reviewed comparison with generic summaries; extraction failure is not a summary dependency. |
| New objects duplicate existing entity/link facts | Keep attributed objects separate; require a later explicit trust/identity projection before changing graph semantics. |

## Approval and execution boundaries

The user approved these six phases and the shared evidence / registry
architecture, starting with Phase 1 and an 8K classifier context. No backward
compatibility or preservation of old development data is required. Initial class coverage is bounded
to the two active personal-topic schemas; future classes use the same machinery. Object inspection in document detail precedes the separate association-review
workflow.

After plan approval, implement and verify bounded phase slices and report their
outcomes. Activation of personal-data processing, an installed app/backend
restart, any additional hosted evaluation cohort/spend, and association factual
use remain concrete actions with their own existing authorization boundaries.
This plan does not demand new approvals for routine reversible implementation
already covered by a later approval to proceed.

Update this plan and the roadmap at verified phase exits. Keep the association
plan's confirmation, correction, rejection, stale-evidence and revocation
invariants; replace its older evidence/extractor implementation slice with this
shared foundation rather than building two competing pipelines.
