# Library backfill review and next-step findings

Review date: 2026-11-23 Pacific. This is a source review supporting the
[corrections and supervised-connections plan](../plans/generic-knowledge-supervised-pilot.md).
It does not enable connections, import finance data or authorize implementation.

## Completion and coverage

The frozen batch finished at **23:20 Pacific on 2026-11-23**: **105/105 runs
succeeded**, covering 93 emails, 11 RSS articles and one long file. New captures
are outside this count. The first pass ended with 103 succeeded and two partial
runs, both caused only by an unavailable summary. One sequential summary-only
retry per affected document succeeded; stable JSON hashes verified that
classification, extraction and entity results were preserved. No full document
inference was repeated to recover those summaries.

| Final persisted check | Result |
|---|---:|
| Classification / entities / summaries succeeded | 105 / 105 / 105 |
| Incomplete classification-label or entity-text scans | 0 / 0 |
| Documents with no current matching class | 29 |
| Documents with multiple selected classes | 36 |
| Class memberships: Finance / Order / Travel / Reservation | 53 / 53 / 3 / 3 |
| Extracted order / reservation objects | 56 / 1 |
| Successful class-extraction results, including empty results | 56 |
| Extracted objects with at least one unsupported field | 53 of 57 |
| Extracted objects missing an identity field | 4 of 57 |
| Objects with semantic binding still unverified | 57 of 57 |
| Retained named mentions / rejected candidates | 888 / 353 |
| Documents reaching the per-window entity candidate cap | 49 |
| Successful summaries explicitly based on excerpts | 11 |

Successful text scans do not imply exhaustive entity recall: the candidate cap
selects at most eight per window. Excerpted summaries remain deliberately bounded.
The large file completed all **16 classification and 55 entity windows** under
the existing limits and selected none of the personal classes. All 888 retained
mention source spans matched their literal names and had reader-support anchors;
none of the retained mention names was `u001` or a URL. These deterministic
checks validate mapping, not semantic entity type, role or factual accuracy.

Of the unsupported fields, 51 are merchant values; structured substring anchoring
is a major explanation, not proof of 51 fabricated merchants. Fifty order-date
values equal the email's message header date: a review target, not 50 adjudicated
errors. Only 26 of 57 object-level evidence quotes passed the exact quote check;
field anchors may still exist independently. These distinctions are prerequisites
for meaningful matching-quality measurement.

The completed controller is unloaded and its automatic launch disabled. Normal
API/worker/source services remain running; final checkpoints, first-pass outcomes,
recovery events and private review snapshots are retained locally.

Models remain D3 4B at 8K, NuExtract3 Q4_K_M and local llama3.2:3b summaries,
with money-only Finance revision 2. The maximum is 64 sequential windows and
1800 seconds per document. No new model, hosted call, source fetch or reembedding
was introduced for this review. See [the operational record](library-backfill-2026-11-23.md).

## Review method and limits

The assistant compared **18 deliberately selected existing originals** with their
stored categories, extracted objects, named mentions and summaries. Selection
covered a visa application/status, the previously reported unrelated technical
article and delivery notice, financial notices, no-category personal mail,
policy updates, ordinary orders, a multi-order message, forwarded content,
receipt, cancellation, no-amount delivery and non-travel appointments.

This is a purposive, risk-aware source review, not a random sample or human gold.
It includes both plausible results and known/high-risk examples. No new Opus
reference labels or local-model reruns were requested to manufacture agreement.
Do not turn these 18 examples or pipeline completion counts into accuracy claims.
Sensitive sources, field values and document IDs remain in the private run's
`review/` directory, not repository fixtures or this report. Its snapshot records
versions and makes the comparisons reproducible without another inference run.

For emails, “original” means the retained selected MIME body and allowlisted
headers; other MIME parts/attachments were not silently fetched or assumed
covered. The RSS and file snapshots retain their own representation/coverage
labels. Human adjudication and broader source/template coverage remain open.

## What is working in the inspected examples

- The visa application is Travel without a reservation object; the unrelated
  technical article no longer receives personal travel/commerce categories.
- The delivery notice has an order-related result with a genuinely missing order
  ID, rather than inventing one from its tracking URL. Its summary has no URL.
  Its inspected named mentions exclude the previously reported tracking token.
- Ordinary order/delivery examples preserve useful reference IDs and item
  quantities; finance notices are often Finance without a fabricated order.
- General policy and personal correspondence can match none of the current
  classes. Visa status plus actual fee information can legitimately match both
  Travel and Finance; multi-label membership itself is not an error.
- Separate document-local named identities remain distinct unless explicitly
  curated. None of this review confirms a cross-document relationship.

These are concrete inspected examples, not a whole-library quality estimate.

## Repairs needed before associations

| Finding from original/result comparison | Why it matters | Planned response |
|---|---|---|
| A healthcare reminder and a haircut appointment receive travel-reservation labels; one produces a reservation object | “Appointment” is broader than travel booking; even a high native score can be semantically wrong | Tighten the registered reservation definition/fixtures; retain independent categories; do not raise every cutoff blindly |
| Sender display-name and subject substrings are present but fail current structured-field anchoring | An empty support list can mean insufficient anchoring rather than a hallucinated value | Generic substring support with exact structured-field provenance; still validate semantic role |
| Message header dates repeatedly populate order dates | A real date in the input is not necessarily the date of the order | Keep observation/order/shipping/delivery time roles separate; no header-date fallback |
| A message with three real orders produces a fourth object for a temporary hold | Correct scalar copying does not establish object identity or grouping | Class/group validation distinguishes order observations, estimated totals and holds |
| The same multi-order summary describes the first order's total as though it covers the entire message | Associations/timelines would amplify a plausible but misleading financial description | Preserve per-object amounts and avoid invented aggregate totals |
| An outgoing payment summary says the user received the payment and overstates a conditional registration step | Direction and conditional status can change the meaning while names/numbers look correct | Source-first role/negation/conditional summary regressions before transaction features |
| Some categories of goods, promotional/footer names and school-name fragments remain questionable named entities | Literal support alone does not validate type, role or significance | Extend generic rejection/type/role examples; allow empty and removed mentions; keep local identity scope |
| Some old generated titles conflict with the actual original subject/body | A misleading display title is neither new source evidence nor a classification gold label | Keep original subject distinct; permit a separate display correction; do not derive exact-value evidence from generated titles |

The inspected retained-email envelopes already contain the original subject as
their source title. The misleading titles above are a display issue, not evidence
that this backfill used generated summaries or generated titles as its input.

An unsupported extraction field is **not automatically false**. For example,
current scalar anchoring requires whole-field equality for structured input, so
a literal merchant embedded in a longer sender field can be marked unsupported.
Conversely, a supported occurrence does not prove its role or object binding.
These two checks must remain separate.

Finance and Travel are topic definitions without extraction schemas today.
Payment notices having no structured payment object is expected scope, not a
failed NuExtract request. Add a registered payment-event schema only when that
phase is approved; do not infer that today's order extraction supplies a ledger.

## Feasibility of a document-only pilot

A read-only preliminary index of existing supported order-reference values found
**18 repeated-reference groups across 44 documents**, containing 39 document pairs
before further scope/role/contradiction checks. This grouping used the same sender
domain as a coarse scope hint. It is an opportunity count, not 39 confirmed or
even fully validated matches: display-name anchoring and object/date roles still
need repair. No association proposal or graph relationship was written.

There is enough existing order correspondence to propose a bounded pilot without
adding Teller, Privacy or another email connector. The sampled travel-reservation
results include unrelated appointments; this review does not establish a genuine
travel booking pair. Use labeled fixtures to verify the second builder contract
if the approved real cohort has none, and report that coverage gap honestly.

## Recommendation for morning review

Approve the first implementation slice: repair source-field support and semantic
roles/grouping/summaries. Then add persistent corrections, followed by registered
order/reservation suggestion builders, explicit review and confirmed-only reads.
Use a detail-first interface with concise actions and source passages, not more
classification jargon or repeated AI disclaimers.

All new pilot connections, exact or fuzzy, require confirmation. Reanalysis must
not overwrite applicable user corrections; changed evidence must invalidate
relevant decisions rather than silently carrying approvals forward. Teller and
Privacy follow this shared lifecycle, with acquisition in stream handlers and
semantic rules in registered modules. The full phase/acceptance/risk proposal is
in [the implementation plan](../plans/generic-knowledge-supervised-pilot.md).
