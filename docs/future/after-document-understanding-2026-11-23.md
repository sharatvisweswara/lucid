# After document understanding: proposed next product steps

**2026-11-23 overnight planning update:** the actionable replacement is now
[Correctable understanding and supervised document connections](../plans/generic-knowledge-supervised-pilot.md),
supported by the [original-source backfill review](../history/library-backfill-review-2026-11-23.md).
The 105-document batch completed at 23:20 Pacific, with the coverage limits and
source findings in that review. The plan sequences evidence/role/group/summary repairs, persistent corrections,
order/reservation suggestions and confirmed reads, then Teller/Privacy. The user
will review it in the morning; implementation has not started. The earlier
inventory and deferred-backfill statements below remain historical context.

**Later implementation update:** D3 8K and the shared validated-entity pipeline
are now installed. The user authorized starting the library backfill; the
[105-document run](../history/library-backfill-2026-11-23.md) started on
2026-11-23. The deferred/legacy-entity statements below describe the earlier
planning snapshot and are superseded by that run record.

Planning only, 2026-11-23. No implementation, source expansion, hosted inference,
backfill execution or live configuration change is authorized by this note.
The user selected D3 4B at 8K, keeping NuExtract multi-object extraction and
class-composed summaries. Backfill is deferred until overnight; its start time
has not yet been selected. The running classifier remains Tev until configuration
is applied. Other/unknown and informational-article experiments did not repair
Tev's false personal labels; those classes were not added to the live registry.

## Proposed focus: make the existing library connected and correctable

Follow-up review: [entity extraction quality](entity-extraction-quality-review-2026-11-23.md)
identifies an additional prerequisite before the association pilot: bring named
mentions into the original-evidence pipeline, validate their types and roles,
and separate mentions from cross-document identity. The existing understanding
backfill does not refresh the legacy entity graph; that rebuild is separate.

The next product step should turn extracted objects into useful navigation and
reviewable connections, rather than add more models or a general graph UI.
Start with the current personal scope: finance/travel topics and order/reservation
objects. Engineering, work and releases remain deferred. Visa/immigration stays
a travel topic without a new visa extraction schema.

Current local inventory: 94 ready documents (82 emails, 11 RSS articles, one
long file). All have original retained material that can prepare analysis inputs.
There are 13 current source snapshots; 81 can be prepared on demand. One long
file requires 19 extraction windows if an extractable class is selected, beyond
the configured 16-window limit. This needs explicit handling for complete coverage,
not a silently successful truncated backfill. Inventory is a snapshot, not a cap
on future sync or a claim that every stored source is complete at its provider.

### 1. Close the understanding feedback loop

After the overnight run, show completed, partial and failed coverage separately.
Review a representative small set of originals, including sources with no personal
category; include agreements as well as mistakes. Provide simple corrections for
wrong categories, missing fields and wrong object/child grouping. Preserve the
source/model output and attribute user corrections separately; make precedence
and reanalysis behavior explicit. Class membership must remain multi-label.
This is a product proposal, not a claim that correction persistence already exists.

Acceptance: a correction is visible in document detail and class-based browsing;
reanalysis neither silently overwrites it nor treats it as a change to the source.
Record model/definition/cutoff versions so later model comparisons can reuse the
same representative review set. Do not fit thresholds on the final evaluation set.

### 2. Pilot suggested connections across existing documents

Implement a small vertical slice of the existing
[supervised association plan](../plans/generic-knowledge-supervised-pilot.md).
That plan's older engineering cohort and Tev baseline need reconciliation before
implementation. Use local models and current personal categories; additional
hosted personal-data disclosure is not implied.

First examples: an order confirmation connected to a shipment/delivery update;
a booking connected to its modification or cancellation. Use typed objects and
scoped references when available. An order ID alone is not globally unique;
merchant/provider scope and object roles matter. Missing scope, contradictory
status, competing candidates and no match must remain visible. Store events
along a timeline instead of replacing a prior confirmation with a later status.

Keep the shared engine generic: versioned evidence and claims, registered typed
association builders, bounded candidate search, proposals, explicit review and
confirmed projections. Stream handlers own acquisition/provider mapping. Class
modules own semantic constraints. No finance-specific branch in the orchestrator.

Present a related-information card with both originals, highlighted evidence,
plain-language reasons, conflicts and alternatives, plus Confirm, Reject and
Later. Fuzzy matches are always suggestions. Even an exact-reference proposal
requires confirmation before factual use in this pilot. A higher rank is not a
calibrated confidence percentage, and rejected pairs must not reappear on every run.
Source/model changes can invalidate a proposal or require renewed review.

Acceptance: a user can confirm, reject and undo a suggestion; confirmed results
cite their evidence; unconfirmed associations cannot silently enter factual answers.
The slice must work for at least two registered association types without editing
the shared engine to recognize finance, travel or a particular source provider.
Use whatever matching documents actually exist; do not invent a pair or broaden
capture merely to fill the pilot. A small clearly labeled fixture can demonstrate
a type absent from the current corpus, separately from real-library results.

### 3. Make connections useful before adding more ingestion

Add class/object filters and a compact order/booking event timeline backed by the
same generic claim/association services. Start in document detail and search;
a dedicated graph canvas can wait. Keep search over attributed source claims
separate from queries asserting confirmed cross-document relationships.

A practical outcome is: open an order and see its confirmation, delivery update
and relevant documents, with the current known status and source evidence.
The travel equivalent is a reservation's confirmation/change/cancellation history.
An unrelated article should simply remain readable and searchable without being
forced into a personal category.

### 4. Bring Teller and Privacy into the same contract

Then pursue the existing
[finance source plan](../plans/finance-sources-and-reconciliation.md): Teller and
Privacy, no CSV and no duplicate email connector. Provider adapters supply typed,
versioned observations. Reuse the proposal/review boundary for order-to-posting
links and cross-account movement legs, including ambiguous and unmatched cases.
Use exact amount/currency representations, preserve distinct account postings,
and avoid counting both transfer legs as independent spending. Domain validation
belongs in registered modules; the shared pipeline stays generic.

## Deliberately deferred

No automatic factual promotion, automatic fuzzy grouping, new engineering/work
classes, ontology-generating agent system, separate graph database or another
large model sweep. Private release/deployment work and its credential gates stay
on the roadmap; this proposal does not mark those complete or start them.

## First reviewable implementation plan

After the backfill quality review, rewrite the association pilot around current
personal scope and an explicit first vertical slice. Separate missing foundation
(corrections, proposal persistence and confirmation enforcement) from the already
implemented source-evidence/classification/extraction/summary work. Show the plan
for user review before dispatching implementation. The older synthetic benchmark
results inform design but do not certify the current corpus or authorize new
hosted uploads.
