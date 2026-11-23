# Entity extraction quality review

Follow-up: the authorized [isolated entity spike](entity-extraction-spike-2026-11-23.md)
has now run on 24 original documents. It confirms that URL removal helps with
URL artifacts, but literal evidence alone does not validate entity kinds or
roles. NuExtract, class guidance and explicit rejection choices were tested;
the core integration/rebuild phases below remain proposals.

Review and proposal only, 2026-11-23. No model inference, downloads, queueing,
application changes or database writes were performed. The reviewed Python files
match the running backend byte-for-byte. D3 4B at 8K is selected for understanding;
the live configuration remains Tev until its deferred configuration change.

## Conclusion

Entity quality is limited by the input, validation and identity model, as well as
the extracting LLM. Changing the classifier will not fix the existing entity graph.
Use the shared original-evidence pipeline to extract grounded entity mentions,
enrich their roles through registered class modules, then resolve identities as
a separate operation. Test NuExtract for this workload before selecting it as the
replacement: its object-extraction results do not establish named-entity quality.

Prioritize this foundation before the supervised cross-document association pilot.
The understanding backfill can remain separate: it updates classes, objects and
summaries, but currently neither re-extracts entities nor rebuilds their links.

## What currently happens

1. Ordinary ingestion normalizes the document, then calls a separate entity
   extractor before scheduling the new understanding job. With understanding
   enabled, the old entity path still runs; it does not consume classification
   or typed object output. See [ingestion](../../src/hermione/ingest/service.py).
2. `extract_entities` uses the normal LLM provider, currently local
   `llama3.2:3b`. It receives the current display title and the first **8,000
   characters** of `normalized_content`. Email display content can already have
   undergone generative cleanup. This is not the original-evidence input used
   by the understanding pipeline. See [extractor](../../src/hermione/llm.py).
3. A single generic prompt requests name/type/description for six types:
   person, organization, project, product, location and event. It already warns
   against IDs, generic topics, code and weak entities. Those instructions are
   largely prompt-only constraints.
4. Accepted names immediately enter the canonical graph. Resolution uses
   NFKC/case/whitespace-normalized spelling plus type, followed by existing curated
   aliases/redirects. There is no per-mention semantic identity resolution.
5. Documents sharing at least two entities get generated `same-topic` links,
   scored as shared entities divided by the originating document's entity count.
   This is co-occurrence navigation, not evidence of a typed factual relationship.
6. The new understanding job publishes its report and optional summary. It does
   not publish `Entity` or `DocumentEntity` rows or reconcile these graph links.

## Findings

### 1. A confirmed URL artifact survives as an organization

The reported **`u001`** entity is still stored with type `organization`. Its two
occurrences in retained original evidence are both inside URLs; neither occurs
outside a URL. The storage pipeline has no check distinguishing a URL component
from a named organization. This explains the observed case without speculating
that the model invented the character sequence.

Rejecting names absent from source would not catch it: the sequence is present.
Validation must consider the evidence region and semantic role. Preserve original
URLs and their clickable display; isolate URL/header/identifier structure for
analysis rather than deleting links from the document or blacklisting all
alphanumeric names. Legitimate named organizations can contain digits.

### 2. There is no stored evidence for the entity decision

The current snapshot contains **196 active entities and 293 document–entity rows**
across **95 documents**, with **zero populated mention contexts**. New ingestion
arrived after the preceding 94-document inventory; neither audit is a fixed cap.
`DocumentEntity.context` exists, but the upsert does not fill it. There are no
per-mention source versions, spans, original surfaces, roles, model/schema
revisions or explicit validation/coverage states in that join record.

A lexical screen, allowing normalized canonical names and all stored aliases,
found original-source spellings for 276 rows. One matched only display text;
16 matched neither representation. These **17 unmatched-original rows are review
candidates, not 17 proven hallucinations**: canonicalization or other legitimate
differences can remove a literal spelling. Conversely, a literal match is not
proof of the correct entity type or identity, as `u001` demonstrates.

### 3. Wire validation admits malformed names

The parser converts arbitrary values with `str(...)` and validates only a
nonempty name and allowlisted type. A model-free probe confirmed that it accepts:

- `{"name": null, "type": "organization"}` as entity name `"None"`;
- a numeric name `123` as `"123"`;
- `u001` as a person when returned with that allowlisted type.

These are reproducible validation behaviors, not claims that those exact malformed
model responses currently exist in the library. The parser has no source input,
so it cannot enforce the prompt's explicit-mention requirement. The 12-entity
limit is also a prompt instruction, not a parser bound. Structured-output requests
help with shape but are not a semantic validation boundary.

### 4. Identity is collapsed too early

Same spelling/type is treated as the same canonical entity across documents.
That is useful for spelling deduplication but insufficient for homonymous people,
locations or products. Different names for one thing fragment until an alias is
curated; identical names for different things can collapse without review.
Descriptions are model-generated and can be copied from the first supporting
document, without claim-level source evidence.

The current library has no aliases or curation events. Existing locking,
merge/alias history and link-reconciliation machinery is useful infrastructure;
it is not entity disambiguation evidence. There is no need for a legacy-data
migration project before changing this development graph.

### 5. Entity mistakes propagate into related-document navigation

There are **274 directed `same-topic` rows**, plus one attachment link, in the
audited snapshot. Their existence is not proof that they are wrong. However,
two incorrectly shared entities can create one, and common genuine entities can
connect unrelated events. There is no rarity/salience weighting, event identity
or contradiction check in that rule. Its score is not a probability.

The related-document surface should distinguish shared-entity navigation from
the upcoming confirmed order/booking/payment relationships. Shared merchant,
traveler or city does not establish the same purchase, booking or person.

### 6. Current coverage and quality evidence are weak

Entity extraction silently supplies only the first 8K **characters**, not an 8K
token context or complete-window coverage. Model output is capped separately.
Malformed output may become an empty entity list; Activity can record the
failure, but the entity join alone does not distinguish no entities from a failed
or incomplete attempt. `mention_count` counts supplied extraction rows by default,
not measured distinct spans in the original source.

The existing parser/prompt tests and graph mutation tests exercise useful
mechanics. They do not establish entity precision, recall, role accuracy or
identity quality on representative originals. The new NuExtract object tests
are likewise not an entity-extraction benchmark.

## Proposed shared design

Keep three distinct concepts:

| Concept | Meaning | Example |
|---|---|---|
| Mention | A source span or structured field refers to a named thing, with tentative type/role | A quoted merchant name in an order |
| Entity identity | Evidence that multiple mentions refer to the same real thing | A scoped provider identity or reviewed alias |
| Association | A claim connecting objects/entities/events | This order was paid by this account posting |

The shared pipeline owns versioned source evidence, job lifecycle, budgets,
coverage, typed validation and publication. Class modules declare additional
schemas and roles; stream adapters own provider acquisition/mapping. No
`if is_finance` logic belongs in the orchestration path.

### Generic mentions plus class-guided roles

- Run a general entity-mention task for every input, including documents with
  no selected personal category. A Netflix article must still be able to mention
  Netflix and named products. This does not reactivate engineering/work classes.
- Reuse already extracted object fields as additional candidates when supported:
  order merchant and named products; reservation provider, traveler and places.
  Add role/context, not another unconstrained guessed description. A typed field
  is still an attributed claim, not a verified identity.
- Classification guides extra roles and instructions; it must not be the sole
  gate for generic names. A false-negative classifier must not erase all mentions.
- Keep order IDs, booking references and amounts as typed object attributes.
  Their presence does not make them person/organization/product entities.
- Reuse NuExtract's list-valued extraction adapter and original-evidence handling
  as candidates for the generic mention task. This needs an explicit typed schema
  and validator; it is not just adding another topical `ClassSpec` unchanged.
- Test whether role-bearing fields plus a generic pass improve precision enough
  to justify the extra inference. Reuse object extraction where possible instead
  of independently asking for the same names again.

Each mention candidate should carry original surface, tentative type, optional
role and object reference, source pointer/span/quote, evidence generation,
extractor/schema revision and validation/coverage outcome. Provider fields retain
their origin; source text and generated descriptions remain distinguishable.
Literal anchors validate occurrence, not semantic role, identity or truth.

### Validate, then resolve, then project

Require bounded strict strings/enums and explicit failure states; reject malformed
names and ungrounded candidates before graph publication. Distinguish a name in
prose from a URL fragment, code token or opaque provider identifier. Validation
must be contextual, generic and inspectable, not an expanding list of email
templates or merchant exceptions.

Resolve mentions through strong scoped identifiers and explicit curated choices.
Ambiguous same-name or fuzzy matches remain identity suggestions rather than
automatic canonical merges. Preserve alternatives and contradictory evidence.
Named-entity extraction and cross-document identity are different quality tasks.

Build a replaceable graph/search projection from applicable mention/identity
results. Reprocessing one document replaces that generation's derived mentions
idempotently, instead of incrementing extraction-row counts as if they were
additional source occurrences. Invalidated evidence must not leave current
entity links. Treat manual corrections as attributed decisions; avoid silently
overwriting them in future reanalysis.

Unconfirmed identity/association suggestions must not become factual joins merely
because two sources have citations. Keep the confirmation boundary described in
the [supervised pilot](../plans/generic-knowledge-supervised-pilot.md).

## Suggested phases, for review before execution

1. **Isolated original-source comparison.** Select about 20–30 representative
   current documents, including ordinary emails/articles, non-personal topics,
   short and long sources, multi-object messages and the known URL artifact.
   Natural examples dominate; a few malformed-wire/homonym fixtures test specific
   failure modes separately. Human review is the reference; a model is not gold.
2. Compare the legacy path, Llama with original evidence, NuExtract generic
   mentions, and NuExtract plus class-derived role candidates. Separating the
   input change from the model change prevents crediting all gains to NuExtract.
   Preserve prompt/model/source/coverage/raw output and use matched coverage in
   the fair model comparison. Report legacy truncation separately. Run locally,
   sequentially and only in an approved execution window; no new hosted upload
   or model loading is approved by this review.
3. Measure mention precision/recall, entity type and role errors, source support,
   boilerplate/URL contamination, false identity merges/splits and latency/memory.
   Inspect agreements as well as disagreements. Freeze a separate review subset
   before tuning definitions or validators; do not count literal support as
   semantic correctness. No invented perfect-accuracy gate or universal model
   ranking follows from this small screen.
4. **Integrate the winning mention path** as a versioned, separately retryable
   understanding stage, with original evidence, complete/partial/empty/failed
   results, Activity and inspectable highlights. Avoid running two competing
   extractors into the canonical graph. Protect publication against stale source,
   policy and correction versions. No compatibility bridge is required.
5. **Rebuild derived entities and related navigation**, separately from the
   classification/object/summary backfill, then proceed to the confirmed
   association pilot. Audit old generated links rather than relabeling them as
   confirmed facts. Keep any human decisions explicit if introduced before rebuild.

No core implementation has started. The follow-up isolated spike is now recorded
in the report linked above; its results inform the remaining integration phases.
The overnight understanding backfill remains deferred and its start time is
still pending.

## Evidence and code locations

- [Model prompt, parser and 8K-character input](../../src/hermione/llm.py).
- [Legacy extraction and scheduling](../../src/hermione/ingest/service.py).
- [Canonical resolution, upsert and generated links](../../src/hermione/graph/service.py).
- [Spelling normalization](../../src/hermione/graph/names.py).
- [Entity and document–entity schema](../../src/hermione/models/knowledge.py).
- [Current understanding publication](../../src/hermione/understanding/service.py).
- [Existing source anchors and strict object validation](../../src/hermione/understanding/validation.py).
- [Private model-free audit](/private/tmp/hermione-entity-review-20261123/audit.json).

Audit access used read-only transactions and bounded statements. Retained sources
were parsed only in the backend; no document text was exported. The lexical
support screen is a diagnostic, not an adjudicated quality score. The focused
`u001` check established two URL occurrences and zero occurrences outside URLs.
