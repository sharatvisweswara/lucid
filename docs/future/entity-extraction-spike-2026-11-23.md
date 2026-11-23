# Entity extraction spike: original evidence, URLs and typed candidates

## Outcome

The shared pipeline can improve entity extraction, but **URL removal and swapping
models are not sufficient by themselves**. NuExtract produced stronger literal
evidence and better types in the inspected Netflix examples. Both models still
turned some identifiers/contact details into named things. An explicit rejection
taxonomy fixed several of those mistakes in a small diagnostic, while leaving
generic-category/date errors. Named mentions, their kinds/roles and cross-document
identity must remain separate decisions.

The requested checkpoint is commit `a92e8f0` on
`codex/document-understanding-entity-spike`: all 81 pre-existing changed/new files
were committed before this spike. No push, application deployment, entity graph
write or library backfill occurred. New work is confined to
`scripts/entity_spike/` and research documentation. Private inputs and raw outputs
stay outside Git.

## Cohort and controls

Collection found 96 ready documents: 84 emails, 11 RSS articles and one file.
The frozen cohort contains **24 originals: 18 emails, five RSS articles and one
file**. It includes the delivery/visa/Netflix regressions, then fixed-hash sampling
across original-length quartiles. Shopping/transactional email is prominent in
this admitted library. This is not a whole-mailbox sample or a new source sync.

Inputs use retained original-text envelopes, not generated summaries or cleaned
display text. The full envelopes are retained privately. A maximum 16,000-byte
view is selected before URL removal so both interventions cover identical original
spans. **21 sources fit completely; three use explicit beginning/middle/end
excerpts.** No whole-source recall claim is made for the excerpted documents.

Primary design is model × source view:

- Llama 3.2 3B, original view and URL-free view, 8K runtime context.
- NuExtract3 Q4_K_M, original view and URL-free view, 32K runtime context.
- The same semantic contract requests original name, one of six entity types,
  optional role and a short literal quote. Llama uses native JSON schema;
  NuExtract uses its native template/instructions interface. The interfaces have
  different enforcement capabilities, disclosed rather than treated as an
  architecture-only benchmark. Output budget is 2,048 tokens.
- A further NuExtract URL-free arm uses selected D3 4B class summary profiles.
  It is limited to **nine paired cases** after the D3 resource interruption;
  15 cases are explicitly unavailable, not negative classifications or extraction
  failures. This tests profile guidance, not reuse of already-extracted object
  fields or a dedicated entity-role schema.

There are 120 final case/arm records: 105 model-backed positions and 15 skipped
guidance positions. Exact duplicate requests are reused by hash: those 105
positions reference **100 unique final entity requests**. The unchanged Llama
requests were reused across the native-template correction. Original sources,
requests, responses, failed attempts and references are available for reanalysis.

Stored legacy entities provide historical context only: their model/prompt/input
provenance is insufficient for a controlled rerun comparison. The model matrix
compares the same new task and source views, not the legacy parser's name-only
outputs against the new quote/role contract.

## URL preprocessing

The isolated view removes URL destinations/tracking components while retaining
readable link labels. Full original URL regions are identified before clipping,
so an excerpt cannot accidentally expose a tail fragment. Email addresses,
message IDs, ordinary text and named digit-bearing brands remain intact.
No original document or clickable display link is edited.

Kept characters retain original offsets. A quote spanning removed Markdown can
map to several original spans; it is never presented as one contiguous original
quote. Omission markers cannot provide evidence. Across the cohort the model-view
text decreased from 118,459 to 107,704 characters, about 9.1%; the delivery example
lost considerably more tracking text.

None of the final four primary arms emitted `u001`. **That does not prove URL
removal alone fixed it:** the new common extraction instructions also explicitly
exclude tracking artifacts, and the raw-input arms already omitted it. Other
URL-only candidates fell from eight in Llama raw to zero URL-free, and one in
NuExtract raw to zero URL-free. Those are literal occurrence diagnostics, not
a population false-positive estimate.

## Structured output and evidence results

"Mapped candidates" means the candidate passed the frozen shape/type/role checks,
its name and quote mapped into retained source spans, the name occurred in the
quote, and its only source occurrences were not inside URLs. **It does not mean
the entity type, role or identity is correct.** Identifiers with the wrong type
can still pass all these literal checks.

| Model/view | Parseable in-bounds documents | Candidates in those documents | Mapped candidates | Median request time |
|---|---:|---:|---:|---:|
| Llama, raw | 24/24 | 287 | 159 | 8.07 s |
| Llama, URL-free | 24/24 | 266 | 119 | 5.42 s |
| NuExtract, raw | 22/24 | 187 | 145 | 6.80 s |
| NuExtract, URL-free | 21/24 | 151 | 125 | 5.47 s |

Candidate totals exclude whole responses rejected by the protocol. Different
output volumes and parseable-document coverage mean these counts are **not entity
precision/recall or a single overall quality ranking**. In particular, URL removal
did not consistently improve quote compliance: Llama's quote mapping deteriorated
despite removing URL-shaped entities.

NuExtract's nonconforming cases were retained without silent repair:

- One technical article produced invalid JSON quoting in both source views.
- The long file returned 32 entities, above the requested/validated maximum 24;
  that same response is reused when the raw and URL-free excerpts are identical.
- URL-free Netflix hit the 2,048-token output cap while copying a long
  acknowledgments passage. It is a failed response, not a successful partial list.

These are decoder/budget/contract findings as well as model-quality limitations.
Native input counts peaked at 3,822 for Llama and 4,289 for NuExtract, below their
configured contexts. They do not establish full-context worst-case performance.

## Semantic spot checks

These checks are agent-reviewed diagnostics, not independent human gold:

| Source/problem | Llama observations | NuExtract observations |
|---|---|---|
| Delivery email | Finds the real merchant/recipient, but also types phone/contact details as locations | Finds the real merchant/recipient and omits the phone in the primary runs; still types an email address as a person/location |
| Visa email | Types an application ID as a project; raw URLs also become locations | Types the application ID as a product even when URLs are removed |
| Netflix systems | Calls Memory Hub a location and generic LLMs a product in both views | Raw result correctly types Memory Hub and MemberLLM as products, Netflix as an organization, and omits generic LLMs; the URL-free result fails its output budget |
| Order notification | Turns references and broad shopping categories into named entities | Also mistakes generic categories for named products |

The delivery's stored historical graph had a phone number labeled as a location
and `u001` labeled as an organization. `u001` is a confirmed extraction mistake;
its two original occurrences are URL components, not a named organization.
The new results improve that example, but no stored entities were replaced.

The role vocabulary itself is incomplete for articles: it has no `author` kind.
Some source-supported names receive overly broad `named_subject` roles. Do not
interpret wire-valid roles as a tested authorship or identity ontology.

## What D3 guidance changed

On the same nine documents:

| NuExtract URL-free variant | Candidates | Mapped candidates |
|---|---:|---:|
| Generic task | 48 | 38 |
| D3 class-profile guidance | 47 | 38 |

Known ID/contact mistakes remained. This bounded test provides no clear quality
benefit from simply appending class summary profiles. It does **not** test the
stronger design of deriving role candidates from merchant/provider/traveler/item
fields already extracted by registered class modules. A general entity task must
still cover documents with no selected personal class.

## Reject-aware diagnostic

After observing the primary failures, a separate **three-case calibration probe**
added identifier, contact-address, phone-number, generic-category, boilerplate and
unknown choices, with rejection-aware instructions. It reuses the same original
URL-free visa/delivery/order inputs. This changes both instructions and the native
choice list; it is not an enum-only causal experiment or held-out evaluation.

The prototype retains only candidates with actual named-entity kinds:

- The application ID becomes `identifier`, and email addresses become
  `contact_address` rather than organizations/locations.
- The delivery case retains its two genuine named mentions, while phone/contact
  details and a message identifier are explicitly rejected.
- The order reference becomes `identifier`, and a promotional navigation heading
  becomes `boilerplate`.
- Errors remain: generic item categories are still products, and the visa's
  generated date becomes an event. Do not claim that negative kinds solve NER.

This differs from adding independent other/unknown document questions: here
the candidate's kind is a categorical choice and can be rejected. The earlier
extra document labels did not compete with the original topic questions.

## Development corrections and resource findings

All corrections and stopped attempts remain in the private archive:

1. An initial sanitizer mistook angle-bracket email addresses for HTML. It was
   stopped after five classifications, before entity inference. The fix preserves
   addresses/message IDs; regression tests cover the case. Its classifications
   were not reused with changed source text.
2. The initial NuExtract adapter used descriptive placeholder strings. Some
   responses copied the role placeholder. The adapter was corrected to use
   `verbatim-string` and native choice lists, following the
   [upstream Ollama example](https://ollama.com/numind/nuextract3). Only NuExtract
   calls were repeated as an explicitly amended protocol; prior outputs are not
   hidden or scored as the corrected model. The existing core object templates
   deserve a separate audit for the same placeholder risk; this spike does not
   demonstrate an existing core object error or change their format.
3. D3's early trace observed warning pressure and swap rising from 6,467 to 8,873
   MiB, approximately 2.35 GiB within that sampled interval. The earlier headroom
   check was lower still. Other applications were not controlled, so this is not
   exclusive physical-memory attribution to D3. Its reported peak model allocation
   was about 5.27 GiB. Intermittent warnings could evade the original sustained
   warning conjunction; the cohort-wide guidance pass was stopped after nine
   complete cases and a stricter absolute 512 MiB swap-growth cap was added.
4. The corrected NuExtract phase and three-case diagnostic stayed at normal
   pressure with **zero observed swap growth**. Peak reported model allocations
   were about 2.50 GiB for Llama and 3.63 GiB for NuExtract across the extraction
   work. These are Ollama allocation metadata, not process RSS, exclusive physical
   RAM or measured CPU/GPU utilization percentages.

Calls were sequential, using the existing cross-process admission lock and
`keep_alive=0`. No new model weights, paid calls or hosted disclosure were needed.
The stricter guard should be used for the eventual overnight backfill; the
previous rough daytime resource estimate is not a guarantee for longer sources.

## Recommended next implementation shape

1. Add a **versioned model-facing view** of original evidence, including URL
   removal and source mappings. Keep raw documents and clickable reader links.
2. Use a dedicated **mention/candidate stage** in the shared pipeline, not the
   old separate display-text extractor. NuExtract is promising for copying and
   typed candidates, but should not directly upsert canonical entities.
3. Add **generic rejection and semantic validation**: opaque identifiers, contact
   details, dates and generic categories must not be forced into person/product/
   location types. Keep typed object references in the object schema. Registered
   class modules can contribute grounded role candidates; shared orchestration
   must not branch on finance or a provider.
4. Before graph projection, test native decoder/schema constraints, bounded quote
   lengths, candidate limits and honest partial coverage for long articles.
   Grammar-constrained NuExtract output is a next test, not a fix verified here.
5. Separate mention identity from canonical resolution. Same spelling is not
   automatically the same person/event. Ambiguous/fuzzy identity and association
   proposals require confirmation before factual use. Review fresh ordinary
   documents as well as these now-exposed regressions before choosing defaults.

No automatic graph rebuild or backfill is included. The existing understanding
backfill still updates only classification, objects and summaries. D3 remains
the selected next classifier; the running app remains on Tev until the deferred
configuration change.

## Verification and retained evidence

- 19 meaningful isolated preprocessing/validation tests pass; Ruff and formatting
  checks pass. No full backend/browser rerun was needed for standalone scripts.
- All 120 final case/arm records are present; final referenced NuExtract calls use
  the corrected native template and exact frozen views. Skipped guidance and
  failed responses remain distinct.
- All 24 selected documents' stored legacy entity sets are unchanged.
- Postflight: backend readiness HTTP 200, no Ollama models resident, normal host
  pressure. Swap remains above the early headroom snapshot; normal pressure and
  released models do not imply that the OS immediately discarded swapped pages.
- [Standalone harness](../../scripts/entity_spike/README.md).
- [Private side-by-side source review](</Users/sharat/Library/Application Support/Hermione/Experiments/entity-spike-2026-11-23/review.private.html>).
- [Private candidate CSV](</Users/sharat/Library/Application Support/Hermione/Experiments/entity-spike-2026-11-23/candidates.private.csv>).
- [Final protocol](</Users/sharat/Library/Application Support/Hermione/Experiments/entity-spike-2026-11-23/protocol.json>).
- [Final audit and resource metrics](</Users/sharat/Library/Application Support/Hermione/Experiments/entity-spike-2026-11-23/final-audit.json>).
- [Full private evidence archive](</Users/sharat/Library/Application Support/Hermione/Experiments/entity-spike-2026-11-23/evidence.private.tar.gz>),
  3,015,440 bytes, 108 payload files; SHA-256
  `9ba60566799c1219492509fe6c878726fc3fdb9385c29a637d147bf188c8a6bf`.
  Every archived payload passed read-back checksum verification. The exact
  executed harness and later analysis/default amendments are retained separately.
