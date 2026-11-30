# Generic document understanding

Date: 2026-11-22. **Implemented and enabled in the local walkthrough; technical acceptance passes.**
The user confirmed classification plus multi-object extraction, with
classification also guiding summarization. The
[phased integration plan](../plans/document-understanding-integration.md) was
approved on 2026-11-22, starting with an 8K classifier context and no backward
compatibility or old-data preservation requirements. This document describes the implementation. After user authorization, the local
walkthrough API/worker/web and signed desktop app were updated and relaunched,
with the 8K pipeline enabled. Broader representative quality review remains open.

## Product contract

Every captured input uses the same understanding pipeline, whether it arrives
through a stream, file, URL, note, API, CLI or MCP. Acquisition and deterministic
provider interpretation belong in source adapters. Semantic dispatch belongs in
a shared engine with registered class definitions. There is no shared-engine
`if is_finance`, sender-specific extractor, or Jira-only summarization path.

An input can belong to several classes. Each class has an independent score and
cutoff; scores do not sum to one. Selected classes can produce zero, one or many
objects, each retaining its own children. A summary can be produced even when
extraction is incomplete, but required ingestion is not ready until all
required stages complete.

Structured fields and unstructured text are complementary evidence. An email's
headers do not replace its body. A Jira issue's typed fields do not replace its
description or comments. Deterministic mapping of structured fields must never
short-circuit extraction from available text. A successful extractor may return
an empty list; missing evidence or failed inference must not masquerade as one.

## Evidence before model transformations

Acquisition carries allowlisted structured fields, original text parts, declared
source types, provider assertions and coverage alongside raw bytes. The shared
ingest service captures an immutable `EvidenceVersion` before generative cleanup
or enrichment. `Document.evidence_generation` points to the current input.

Email cleanup remains a display transformation. Notes retain original UTF-8
bytes and their source title. Jira descriptions and acquired comments retain
separate identities; GitHub retains PR prose separately from fields. Slack
retains the permitted original message transcript rather than only its generated
thread summary. Metadata-only source changes can schedule new understanding
without replacing unchanged embeddings.

Model stages release application transactions before inference. Version and
request-generation checks prevent stale work from publishing into newer inputs.
The required-Understanding upgrade retains matching complete reports and queues
missing work for older records; see the
[current guide](../guides/document-understanding.md#when-processing-is-complete).

## Validated named mentions and identity

Implemented and installed in the walkthrough on 2026-11-23. The enabled
understanding path replaces the separate
display-text entity extractor with:

`URL-free original evidence → candidate mentions → rejection/validation → identity resolution`

`understanding/views.py` removes URL destinations and tracking text only from
model-facing views, preserving readable link labels and mappings to original
Unicode character positions. Original documents, reader links and evidence are
unchanged. Classification, object extraction and summaries also use this view;
an explicit URL field is still retained as structured source evidence, not an
entity name inferred from URL components.

`understanding/entities.py` uses the configured NuExtract model at 8K with
6,000-byte overlapping windows. Each window requests at most eight names, a
specific kind, optional role and a short source quote through a native constrained
schema. Non-entity kinds are explicit: identifiers, contact details, dates/amounts,
generic categories, boilerplate and unknown. Generic deterministic rejection and
literal source anchoring precede a separate constrained verification request.
Verification uses the same model and source, so it is not independent factual
corroboration. It cannot invent or rename candidates. A reformatted quote can be
replaced with actual source context only when the literal name has one unambiguous
occurrence; ambiguous or absent names are rejected.

Reports retain accepted mentions, rejected candidates/reasons, window outcomes,
coverage and original source anchors. Candidate limits describe a bounded
selection, not exhaustive entity recall. A completed scan can reach that limit;
failed windows, sampled evidence and window-budget exhaustion remain partial.
Raw extraction/verification responses are private diagnostics omitted by default.

`understanding/identity.py` publishes only validated mentions under the existing
source/policy/request-generation fence. Same spelling alone creates a
document-local name cluster, never an automatic cross-document identity. Explicit
aliases or uniquely user-curated canonical names can resolve to an existing
identity; ambiguous curated names stay separate. Repeated publication replaces
generated joins and counts distinct spans idempotently. Same-topic navigation is
reconciled after publication. Fuzzy association and confirmation remain separate
pilot work. No new fuzzy matcher or confirmed factual relationship is added here.

The `entities` retry stage works without classification/summary and does not
refetch or re-embed content. Same-input retries that completely fail model
evaluation retain the last successful validated names with an explicit notice.
Entity-only retries copy prior stage reports before updating them, preventing
failed retries from overwriting their own fallback evidence. Full reprocessing
requests a retry even when the source generation is unchanged. Understanding is
required for new ingestion.

Apply migration `d0f3a6b9c2e5` before running the new code. It adds identity scope
to the active entity uniqueness key. It does not backfill or reevaluate existing
names. The [32-document comparison](../history/entity-pipeline-2026-11-23.md)
records improvements, residual errors and runtime costs.

## Common source envelope

`SourceEnvelope` is the versioned immutable analysis contract stored in
`EvidenceVersion.payload`. The adapter states what was actually acquired; the
contract does not imply unavailable provider fields or parser metadata exist.

| Component | Required meaning |
|---|---|
| Identity | Source, provider/account scope, external ID, document ID and source revision; source title distinct from generated display title. |
| Structured evidence | Allowlisted source fields, their types and JSON Pointer anchors. Keep provider assertions separate from model inferences. Never forward arbitrary `source_meta`, credentials or transport configuration. |
| Text parts | Stable part IDs, original or deterministically derived text, author/time where available, and offsets into that exact representation. Separate body, description, comment and message parts. |
| Document structure | Canonical document/page/table structure and related attachments when actually acquired. Record parser/OCR revision and coverage. |
| Provenance | Source-content hash, capture time, source-effective time when supplied, representation hash/revision and transformations. |
| Coverage | Available, omitted, not fetched, unsupported, partially parsed or truncated parts. Absence of a fetched part is not a negative extraction result. |

Keep original captured evidence, deterministic analysis text, cleaned display
text and generated summaries distinguishable. Offsets cite an immutable
representation; a displayed cleaned version must link back to that evidence.
Deterministic parsing may remove markup, but records its transformation and does
not claim byte-for-byte equivalence with the original.

| Input | Structured evidence | Text to analyze as well |
|---|---|---|
| Email | Original subject/from/date and message identity | Selected acquired MIME body, deterministically converted; attachment documents separately when already captured. |
| Jira | Issue key/type/status/assignee/priority and source timestamps | Description and each acquired comment, preserving comment identity and chronology. |
| GitHub | Repository/PR identity, state, labels and source timestamps | PR body and any comments actually acquired; do not imply unfetched comments were analyzed. |
| Slack | Workspace/channel/thread/message identity and timestamps | Original messages permitted by existing capture rules, not only the generated thread summary. |
| RSS / URL | Feed/entry identity, publication data, fetched URL | Actual acquired entry/article content with acquisition coverage stated. |
| Note / text / markdown | User-supplied title and source identity | Original user text. |
| Parsed files | Filename/type and canonical structure where available | Page/section/table text, including OCR where the parser actually produced it. |

The same contract can later accept structured transaction records or timestamped
transcripts. It does not add Plaid, Privacy, calendar or media acquisition in
this initiative. Do not fetch skipped email bodies, new comment pages,
attachments or archives merely to fill an envelope.

## Class registry and dispatch

Separate source kinds, broad topic facets and extractable semantic classes.
`email` is a source kind; `finance` is a topic facet; `commerce.order` is an
object-bearing class. A financial document need not contain an order. A hotel
reservation may have finance and travel facets without being a merchant order.

Use a static, reviewed registry. Each class definition owns:

- Stable ID/revision, definition, inclusion/exclusion examples and classification
  question, with an independently configurable cutoff.
- List-valued extraction schema, child grouping, optional fields, scope/identity
  rules, instructions and domain validation hooks.
- Optional deterministic mappings from supported structured source assertions.
- Summary focus/profile, with a bounded rule for composing it with other classes.

The active registry is focused on personal topics: `finance` and `travel`
facets, with `commerce.order` and `travel.reservation` extraction. Finance means
money, payments, billing and financial-account activity. Commerce alone is not
Finance: order, shipping and delivery updates without financial details remain
eligible for the order class independently. Travel includes
immigration, visas, passports and entry-permit applications, requirements and
status updates. These are topic-only unless the source also contains an actual
reservation; no immigration/visa schema or destination field is added. Engineering,
work issues and software releases are deferred and absent from the active registry.
Expanding to
invoices, account movements or other event kinds requires registry/schema work
and fixtures, not conditional branches in the engine. Provider field mappings
stay in source adapters; the engine consumes typed evidence.

Evaluate independent class questions directly. Topic facets are useful for
navigation and summaries, but must not be a mandatory gate that prevents a
specific class from being considered. Broad-topic success from the spike does
not validate these finer class definitions; they need explicit evaluation.

All input modes are eligible for the registered classes. A source adapter may
also supply an explicitly declared registered type as a separately
attributed dispatch input. The applicable class runs even if its model score is
low; retain that disagreement rather than replacing the probability. A provider
type neither suppresses other classes nor skips extraction from available text.
Only explicit adapter mappings supply these types; the engine does not guess
semantic classes from a provider name.

Persist scores, cutoffs, selected classes and coverage. Tev's selected model
configuration advertises 262,144 positions, but its downloaded parameters set
`num_ctx=2048`. That is a runtime default, not the architectural ceiling. Use
a per-model **8,192-token context** initially, as approved by the user; measure
quality and resources before later increasing or decreasing it.
Ollama 0.40.17 separately caps Tev SystemOne text/schema requests at 64 KiB;
raising `num_ctx` does not remove that API limit. See the
[model configuration](https://ollama.com/library/tev1:0.8b-mxfp8/blobs/b1634f0b9f18),
[default parameters](https://ollama.com/library/tev1:0.8b-mxfp8/blobs/1e02595d3ae5)
and [versioned API implementation](https://github.com/ollama/ollama/blob/v0.40.17/server/routes.go#L957).

For input exceeding the validated runtime or API budget, use bounded
deterministic windows with stable offsets and explicit coverage. Record
per-window scores and the aggregation rule; a maximum of probabilities is not
a calibrated probability for the whole document. Never silently clip input or
turn context overflow into “class absent”.

## Shared processing graph

```mermaid
flowchart TD
    A[Acquire structured fields and text] --> E[Version immutable evidence]
    E --> I[Chunk and index original analysis content]
    E --> C[Independent class decisions]
    C --> X[Registered multi-object extraction]
    E --> X
    X --> V[Validate and retain attributed objects]
    C --> S[Compose class-guided summary]
    E --> S
    V -. Optional supported fields .-> S
    V --> R[Inspect objects and provenance]
    V -. Later association pilot .-> P[Suggestions requiring confirmation]
```

Extraction and summarization share the class result and evidence, not a chain
of success dependencies. A summary can use validated extracted fields when
available within its budget, but must still work from source evidence when
extraction is empty, incomplete or failed. A class result unavailable in time
falls back to generic summarization and remains visibly unavailable.

No stage extracts exact values from a generated summary. Retrieval indexing
uses source-derived content; it is not replaced with extracted objects. A
summary may exist after a partial attempt, but a newly ingested document does
not become ready until required Understanding completes and is published.

### Multi-object extraction and validation

Class specs register extraction instructions, field descriptions, semantic
validators and summary checks. Shared services dispatch through the reviewed
registry; domain rules live in `understanding/class_rules.py`, not provider/topic
branches in orchestration. Order schema revision 2 distinguishes `total`,
`estimated_total` and `authorization_hold`, retaining lexical amounts/currency.

Structured scalar support includes escaped pointers, code-point offsets and
representation/decoding metadata. Literal support and field role are distinct:
message timestamps are not event dates, progress navigation is not a current
status, and an amount in another order section is not this order's total.
Excluded values/children and rejected objects stay in the report; only accepted
objects occupy `objects[]`. `identity_supported` checks literal field support,
not globally resolved identity; `binding_verified` remains false.

Class-specific summary predicates can reject a recognized contradiction and use
a source sentence or conservative scope-only summary. Rejected output and reason
codes are retained. `not_flagged` is not a truth verdict. Entity validation also
withholds navigation-only labels and incompatible type/role interpretations
without inventing names or retyping them. These checks trade some recall for
precision and preserve unresolved cases for later correction.

The public shape is `class_id -> objects[]`, with per-class status and provenance
outside the object schema. An order owns its own `items[]`; a reservation owns
its segments/passengers. Do not flatten IDs and children into parallel arrays.
One object and an empty list are ordinary cases of the same contract.

Structured assertions and text-derived candidates enter the same typed object
validation layer with their origins intact. Exact scoped identity may combine
support for the same object. Ambiguous identity, conflicting values and
historical statements remain distinguishable rather than being overwritten.
For example, a Jira comment quoting an old status must not replace the current
provider status, and the email send date is not an inferred purchase date.

Validation is layered: strict JSON (reject duplicate keys), schema/types,
scoped identity, nested parent-child structure and evidence/context checks.
Semantic role and parent binding remain explicitly unverified source claims. Literal
occurrence of an ID somewhere in the source is insufficient to prove that it
belongs to an order rather than a reservation. Class-specific rules live in the
registry; shared code performs dispatch and records results.

Missing scalar values remain null. Preserve identifiers lexically, including
leading zeros. Typed quantities/amounts use explicit conversion rules and exact
decimal semantics, retaining original text; never coerce an identifier or
silently repair a wrong value. Unsupported fields remain unsupported claims,
not verified values. Keep rejected candidates and bounded diagnostics separately
from admitted objects so one bad object need not erase unrelated valid classes.

### Class-guided summaries

Keep the existing short `Summary.summary` and longer `abstract` presentation
contract. Compose one document summary from relevant class profiles and source
evidence; do not issue an unbounded request per object or choose one winning
class that suppresses the others.

| Profile | Useful emphasis |
|---|---|
| Commerce order | Merchant, order status, scoped references and important items/totals, keeping different orders separate. |
| Reservation | Provider, itinerary/stay, dates and status; distinguish a booking reference from an order ID. |
| Travel / immigration | Purpose, application status, requirements, deadlines and next steps; include itinerary/dates/locations when present. No visa-specific extraction. |
| Generic / mixed | Cover the main content without inventing a class-specific record; combine relevant facets within the length budget. |

Structured fields can guide a summary while available text is still analyzed.
Empty extraction must not remove useful prose. Short important documents can
receive a summary even when the old length-only heuristic would skip them.
Expose partial coverage rather than silently using only a fixed character prefix.
Short card summaries contain no raw URLs; original body links remain usable.
Initial real local-model examples covered two orders and mixed travel/release
content. These are useful smoke checks, not representative quality estimates.
Long summaries use bounded original-source excerpts: beginning/end, supported
object quotes and distributed middle spans, with exact coverage recorded.

## Models and resource ownership

Start with the spike's replaceable local baseline:

| Capability | Default runtime |
|---|---|
| Classification | Tev1 0.8B MXFP8 through Ollama's native SystemOne decision interface. |
| Extraction | NuExtract3 Q4_K_M through its native template/instructions interface. |
| Summarization | Existing configured summarization model, with class-aware prompts; selection can change independently. NuExtract is not the prose summarizer. |
| Evaluation control | Opus through OpenRouter only for an explicitly approved evaluation cohort/budget, not an automatic production fallback. |

Configured model names, context and registry/prompt fingerprints identify each
run. Local acceptance records the actual cached weight digests; policy hashes
do not independently detect a tag being reassigned to different weights. Verify
the selected images can reach host Ollama before installation. Do not install these runtimes into core
dependencies merely because the isolated experiment used them.

The existing `lucid.decisions` service implements a fixed four-label email
triage shadow rubric. Preserve that policy boundary; do not reinterpret its
scores as content classes. Reuse suitable low-level transport/lifecycle ideas,
with separate capability contracts and explicit native endpoint support.

Coordinate model admission across workers and interactive work, not only within
one process. Use bounded concurrency, context/output limits, timeouts and
cancellation; yield to interactive work and record resource failures. Do not
force-unload models owned by unrelated tasks. Retry resource/transient failures
through explicit stage retries without changing model, evidence, prompt or data
route silently. Each native classifier question runs sequentially; classifier
and extractor requests use `keep_alive=0` to release their owned resident model
after the request. This trades load latency for lower overlapping residency. No LFM or larger classifier evaluation is needed for implementation.

## Persistence, updates and trust

Postgres stores `EvidenceVersion` and `UnderstandingRun` rows. A run contains
versioned classification windows, per-class nested objects and summary coverage
in JSONB; objects are not copied into a separate graph. Model responses remain
private and cascade with document deletion. There is no independent age-based
pruning of evidence versions yet. Raw model responses are omitted from normal
API reads and are available only through explicit diagnostic inspection.

Generation keys include relevant input hashes and registry/schema/prompt/model
revisions. Structured-field changes can invalidate classification, extraction or
summary even when body text is unchanged; unchanged text need not be re-embedded.
Snapshot evidence, release the transaction, perform model work, then publish
using a short generation-checked transaction. Old in-flight work cannot overwrite
a newer source version, summary, or user correction. Retry individual stages.

Distinguish pending/running/succeeded/partial/failed/unsupported/cancelled and
stale outcomes. An empty successful extraction is distinct from not attempted,
not selected or unknown. Summaries identify fallback/coverage internally without
burdening ordinary card text with implementation detail. Activity shows stages,
counts, outcomes and safe reasons; API inspection shows probabilities and provenance.

When a registry/policy changes, prior-policy results are marked stale and omitted
from current inspection until analysis is rerun. Removed classes and their objects
therefore do not remain current UI results.

Objects are attributed source claims, not automatically confirmed world facts.
Do not silently turn them into existing entity/link facts. During shadow rollout
keep legacy graph enrichment separate; any later projection needs explicit
identity, duplication and trust rules. Model retries and derivative cleanup must
preserve user corrections and review history.

Cross-document association builders are a dependent initiative governed by the
[supervised pilot](../plans/generic-knowledge-supervised-pilot.md): fuzzy matches
are suggestions and every new association needs confirmation before factual
use. Parent-child structure extracted within one source object is not itself a
confirmed cross-document association.

## Evidence and limits

The [cardinality spike](../future/tev-nuextract-object-cardinality-spike-2026-11-22.md)
supports the multi-object representation: controlled cases retained two and three
orders with correctly grouped items. It also exposed missed classes, wrong-kind
objects, invalid JSON and incomplete fields. Arrays did not win every quality
metric on the original-email cohort. The
[classifier comparison](../future/decision-model-classification-comparison-2026-11-22.md)
supports starting with a small Tev model, not treating its probabilities as
calibrated certainty. Real travel/engineering positives and independent human
labels remain limited. These are reasons for visible provenance, partial states
and a supervised rollout, not for returning to a single-object design.


Implementation evidence and current limits are recorded in
[local integration acceptance](../history/document-understanding-2026-11-22.md).


## Immutable interpretations and corrections

`understanding/corrections.py` owns immutable `UnderstandingRevision` /
`UnderstandingObjectRevision` snapshots, append-only `CorrectionDecision` /
`CorrectionOperation` records, `UnderstandingState`, and indexed
`EffectiveCategory` projections. Model data and user assertions have distinct
origins. Document-row locks serialize model publication and edits; expected
interpretation/correction versions and unique idempotency keys guard retries.
No inference runs inside those transactions.

The effective service applies compatible, non-revoked decisions to the latest
immutable model data. Cross-revision object mapping requires a unique, supported
source identity, or an exact same-revision object UUID. A missing/ambiguous mapping
retains the corrected class view and exposes the latest model separately. Source
and per-class contracts govern applicability independently of unrelated classes.
Undo appends an event. All private correction content cascades on document deletion.

The same view supplies API/MCP detail, category filters, scoped retrieval and
named-mention publication. Source replacement withdraws current projections.
Summary rows have a current flag; corrections invalidate it and explicit refresh
consumes the effective view with a correction-version publication fence. User-only
values are separately attributed, never converted into manufactured source quotes.
The [phase 2 record](../history/understanding-corrections-2026-11-24.md) documents
verification and the still-separate association lifecycle.
