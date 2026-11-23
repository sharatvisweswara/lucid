# Generic knowledge extraction and association: research and decision gates

Research date: 2026-11-16 (America/Los_Angeles; execution continued into 2026-11-17 UTC). Status: **research proposal, not an implementation authorization**. Companion: [isolated spike results](generic-knowledge-extraction-and-association-spike-results.md).

Requested research model: Astra. Orca's `worker-list --run run_be8d245e7f40 --json --full` reports `projection.provider = {"id":"codex","model":"gpt-6-astra"}` for dispatch `ctx_81baa5ac01b4`. This verifies the selected model reported by Orca, not a separately attested serving checkpoint. No numeric effort was inferred. No helper agents were used.

## Recommendation and scope

Build toward a **versioned class registry, source-grounded claims, and a generic proposal/decision engine in Postgres**. Borrow temporal provenance and incremental invalidation ideas from Graphiti; evaluate open schema discovery as a quarantined suggestion path. Treat probabilistic linkage as a replaceable candidate scorer, followed by class-declared hard constraints, assignment and review. Keep graph-assisted retrieval downstream of these records. Do not adopt a graph framework, new database, agent framework or local model on the strength of this research.

The registry must encode semantic contracts rather than hide a finance-specific pipeline behind names. The shared engine owns scheduling, evidence addressing, validation dispatch, versioning, candidate execution, decisions and publication. Classes own field definitions, extraction instructions and domain validators. Source adapters own provider identity, acquisition and normalization. Association builders consume typed claims from multiple classes without inspecting `stream.kind`, provider names or email senders to select their algorithm.

The isolated experiment supports this boundary, not a production algorithm choice. Its exact-key baseline accepted 5/9 positive links with no false accept; a weighted global assignment accepted 9/9 and **one false link despite zero constraint violations**. These are hand-authored synthetic extracted records, not measured model quality. Even unique, perfectly amount-compatible candidates can refer to different real events. Keep soft links as reviewable proposals until independently evaluated.

Finance is one extension family: Teller observations, Privacy instrument/funding evidence, and existing email/documents. CSV and another email connector are out of scope. Travel and engineering examples below are necessary architectural tests, not additional source-expansion commitments. Deployment and operations remains the active roadmap focus.

## What Hermione actually has

Read-only code audit at `3b38747fe0cd3a9b35d54f58fde70457049cae92`; observations below refer to that baseline. The roadmap and coordinator-owned finance draft were read but not changed. Separate email bugfix branches were neither edited nor required. No Lucid runtime, database, raw data or credentials were read; this report does not independently re-audit the draft's Lucid claims.

| Existing seam | Observed implementation | Consequence for eventual integration |
|---|---|---|
| Acquisition/streams | `ingest/acquire.py::AcquiredContent` contains bytes, content type, title and metadata. GitHub/Jira adapters create it; `workers/streams.py::poll_stream` dispatches on stream kind. `streams/service.py` uses stable stream/external identity and reprocess paths. | Provider-specific dispatch is appropriate here. A new observation envelope can accompany normalized content; provider identity must not leak into shared semantic routing. |
| Processing | `ingest/service.py::_run_pipeline` normalizes, chunks, embeds, summarizes, extracts entities and references. Entities/links are nonfatal after document readiness. It currently has email cleanup and RSS title special cases. | Add an independent, versioned enrichment seam; do not claim the current engine is already fully source-neutral. Capture evidence before lossy cleanup. No need to make document readability depend on every class extraction succeeding. |
| Mutable evidence | `reprocess_document_from_stream` replaces bytes/metadata in place; `_clear_document_derivatives` removes chunks, summaries, document entities and many links. | Current document ID/chunk ID is insufficient for immutable claim citations. Preserve source and representation versions before replacement; do not put durable manual association decisions in disposable links. |
| Entity extraction | `llm.py::extract_entities` requests six named-entity types, limits input to 8,000 characters and output to 12 entities; invalid output may become an empty list. | Useful discovery helper, not a complete event/claim extractor. Empty-success, incomplete input and model failure must be distinct in the new contract. |
| Entity curation | `graph/service.py::upsert_entities` resolves normalized name/type and curated aliases; models include redirects and append-only `EntityCurationEvent`. | Reuse the curation pattern and explicit canonical IDs, not name equality as proof of account/event identity. `DocumentEntity` aggregates mentions and lacks exact per-mention anchors. |
| Existing relations | `reconcile_document_links` generates directional `same-topic` links from at least two shared entities; score is overlap/total. `extract_cross_source_links` branches on GitHub/Jira/Slack kinds and resolves regex references to existing documents. | These are navigation relations, not factual probabilities or monetary allocations. Generic scoped-reference claims should eventually replace the source-dependent reference path and retain unresolved references for late arrivals. |
| Persistence | `models/knowledge.py::Link` has two document FKs, string type, float score and text evidence. `Document` has current raw/normalized/canonical content; `Chunk` has page/section metadata. | Do not squeeze structured events, allocations, evidence versions and decision history into the current `Link.evidence` string or pretend finance objects are document IDs. |
| Retrieval/citations | `query/service.py` fuses vector/full-text results; `answer` deduplicates anchors to one top chunk per document. `api/schemas.py::Citation` is document-based, with optional chunk/page/section/text. | Add claim-aware structured retrieval and versioned evidence citations alongside current document search. A retrieved chunk is not proof of every generated assertion. |
| Worker/Activity | Procrastinate wrappers carry job IDs; Activity uses explicit stages/statuses/count allowlists, short independent best-effort journal writes and lifecycle leases. `streams/queue.py` supports atomic scheduling through a caller transaction. | Reuse workers and durable queueing; extend Activity vocabulary deliberately. Activity is operational telemetry, not the authoritative claim/decision journal. |
| Deciders | `decisions/contract.py` is the four-label `screen-v1` email rubric with bounded inputs and explicit score semantics. `decisions/service.py` says majority agreement is not confidence; unknowns/ties/failures are distinct. | Reuse provenance/abstention discipline, not the rubric or majority voting as factual truth. Different extractors agreeing can share the same hallucination. |

Paths are relative to `src/hermione/`. The [finance planning draft](../plans/finance-sources-and-reconciliation.md) correctly identifies exact money, source observations and review needs, but these should be class extensions over the common claim/association lifecycle described here.

## Focused evidence comparison

Labels: **D** = documented behavior/source code; **P** = authors' published evaluation claim; **I** = this report's inference; **O** = locally observed spike behavior. Paper results below are not replicated. Retrieval/QA improvements do not establish extraction truth, event identity or financial reconciliation precision.

| Approach | Representative primary evidence | What it actually contributes | Tradeoff and Hermione decision |
|---|---|---|---|
| **A. Schema/class registry + structured extraction + typed proposals + constraints** | [KAG paper](https://arxiv.org/abs/2409.13731), [KAG code/docs](https://github.com/OpenSPG/KAG), [SHACL](https://www.w3.org/TR/shacl/) | **D:** KAG combines schema-aligned knowledge, chunk/graph indexing and logical-form reasoning; schema-constrained extraction is documented. SHACL validates graph shapes. **P:** KAG reports multihop QA F1 improvements, not bank reconciliation. | **I:** Best starting boundary for exact fields and explainable review. Shape validity does not prove source entailment. Adopt the pattern in existing Python/Postgres, not the entire OpenSPG runtime. Class schemas require maintenance and can miss new concepts. |
| **B. Open/schema discovery followed by alignment** | [EDC, EMNLP 2024](https://aclanthology.org/2024.emnlp-main.548/), [implementation](https://github.com/clear-nus/edc) | **D:** Open extraction → relation definitions → canonicalization; supports a target schema or self-generated schema; schema retrieval can guide refinement. **P:** Evaluated on three KG construction benchmarks. | **I:** Valuable for discovering missing classes/relations; too easy to collapse distinctions such as “authorized”, “settled” and “funded”. Store proposed vocabulary/mappings with examples; require reviewed registry revisions before operational use. Do not let every email invent executable schema. |
| **C. Temporal/event-centered provenance with incremental resolution** | [Zep paper, Jan 2025](https://arxiv.org/abs/2501.13956v1), [Graphiti](https://github.com/getzep/graphiti), [PROV-DM](https://www.w3.org/TR/prov-dm/) | **D:** Graphiti tracks episodes, entities, temporal edges and invalidation, supports prescribed types and incremental graph construction. PROV-DM separates data, producing activities and agents. **P:** Zep evaluates memory QA; its reported DMR accuracy is 94.8% versus 93.4%, not an extraction precision metric. | **I:** Adopt episode/evidence lineage and validity/transaction time concepts. Model-detected contradiction must propose supersession, not automatically erase competing claims. Events need identity separate from entity-name matching. Graphiti's graph-store requirement is not justified for Hermione yet. |
| **D. Learned/probabilistic linkage + constraints + review** | [Splink theory](https://github.com/moj-analytical-services/splink/blob/master/docs/topic_guides/theory/probabilistic_vs_deterministic.md), [current repository](https://github.com/moj-analytical-services/splink) | **D:** Fellegi–Sunter evidence weighting, parameter estimation, blocking and explainable comparison features. Structured records with several informative fields are its target. | **I:** Most relevant materially different scorer after reliable extraction. Fit per relation/task, not one universal “same thing” model; correlated fields and biased blocking affect estimates. Pair scores do not solve capacities, splits or contradiction policy. **O:** The separate hand-weighted assignment spike recovered more positives but made a false match; this is not a Splink result. |
| Retrieval layer: GraphRAG | [paper v2, Feb 2025](https://arxiv.org/abs/2404.16130v2), [indexing dataflow](https://microsoft.github.io/graphrag/index/default_dataflow/), [repository](https://github.com/microsoft/graphrag) | **D:** Entity/relationship extraction, optional claims, communities and summaries. **P:** Better comprehensive/diverse answers to global questions in the paper's setting. | **I:** Potential later corpus synthesis index. A community summary cannot authorize a confirmed payment link. Current README explicitly places the project largely in maintenance mode. |
| Retrieval layer: LightRAG / HippoRAG 2 | [LightRAG v3](https://arxiv.org/abs/2410.05779v3), [code](https://github.com/HKUDS/LightRAG); [HippoRAG 2 v2](https://arxiv.org/abs/2502.14802v2), [code](https://github.com/OSU-NLP-Group/HippoRAG) | **D:** LightRAG combines graph/vector and dual-level retrieval with incremental updates. HippoRAG 2 combines passage integration and Personalized PageRank. **P:** HippoRAG 2 reports a 7% associative-memory improvement over its embedding comparator. | **I:** Compare only after trustworthy claims exist and Hermione has retrieval failure cases. Neither paper establishes exact allocation or durable user rejection handling. Graph traversal can spread a single bad identity merge. |

Two newer extraction directions sharpen, but do not replace, the recommendation:

- **Anchor-constrained extraction:** [AEVS, 9 March 2026](https://www.mdpi.com/2073-431X/15/3/178) discovers source anchors, extracts against them, then verifies/restores and supplements triples. The paper reports 2.83–4.28 LLM calls per sample and hallucination rates varying substantially by model/dataset. **I:** Anchor IDs and quote checks are worth implementing at the contract boundary; token-valid anchors still do not prove predicate, polarity or time correctness. Runtime/code portability and model-weight licensing were not established here; no adoption recommendation follows from its abstract.
- **Post-extraction refinement:** [GraphRefine, ACL July 2026](https://aclanthology.org/2026.acl-long.1353/) describes a fine-tuned refiner that can delete, edit or rewrite draft triples. **I:** Useful eventual repair comparator, but corrections must remain new attributed proposals. An LLM rewrite must not silently mutate evidence or confirmed decisions. Reusable checkpoint/license and local hardware feasibility remain unverified; no numerical accuracy claim is imported into Hermione.

### Revisions, maintenance, runtime and local-first fit

Repository revisions were fetched from the public GitHub API; dates are **last commit dates**, not release dates or proof of maintenance quality. All seven repositories reported `archived: false`. README/package metadata snapshots are in the external spike directory's `sources/`; precise URLs below pin the inspected revisions. Licenses listed are repository-declared code licenses, not licenses for downloaded models or datasets.

| Project / inspected revision | Commit date UTC / license | Runtime and Postgres fit (documented unless marked inference) |
|---|---|---|
| [Graphiti `869c1b2`](https://github.com/getzep/graphiti/tree/869c1b279e01a2767a464581e1cb657ce0e39271) | 2026-11-15 / Apache-2.0 | Python ≥3.10; documented Neo4j/FalkorDB/Neptune backends. OpenAI-compatible local endpoints including Ollama are documented through `OpenAIGenericClient`; structured-output reliability is explicitly a concern with small models. No documented Postgres backend in inspected README. **I:** Additional graph process/operations with unproven benefit here. |
| [KAG `fdab15b`](https://github.com/OpenSPG/KAG/tree/fdab15b3929d2ee40dfcdd388f90233096a6afc9) | 2026-01-28 / Apache-2.0 | OpenSPG engine; documented Compose stack; Python dependencies include Neo4j and Ollama. README latest listed release is 0.8.0, June 2025, not necessarily latest available release. **I:** Too much parallel infrastructure for a class-extraction seam; local adapter availability does not establish local extraction quality. |
| [EDC `02aad17`](https://github.com/clear-nus/edc/tree/02aad17e2fc1e9845c84746b384e7fd3160edc1a) | 2024-08-13 / MIT | Research implementation supports tested OpenAI models and local Mistral-7B via Transformers; default schema embedder is also 7B and README warns of compute. No Postgres persistence layer claimed. **I:** Older code/large default models favor adapting the method behind our contract over adopting its runtime. |
| [Splink `f319070`](https://github.com/moj-analytical-services/splink/tree/f319070e56c5b3666ec512811ac1820070f6f2e5) | 2026-11-11 / MIT | Current pyproject requires Python ≥3.10; DuckDB dependency, optional Spark/Postgres. Postgres extra currently uses SQLAlchemy + **psycopg2-binary**, whereas Hermione uses psycopg v3. No LLM needed. **I:** Strong next isolated scorer candidate, but not dependency-free or an automatic drop-in shared-session component. |
| [GraphRAG `34b2b67`](https://github.com/microsoft/graphrag/tree/34b2b67ae4601ad0b47bcd179fbe3f2a23aa0857) | 2026-11-02 / MIT | Inspected workspace Python ≥3.11,<3.14; multiple pipeline packages/model calls. Explicit maintenance-mode notice. **I:** A custom model/provider integration would need a schema/quality check; no reason to add its indexing lifecycle for record association. |
| [LightRAG `327d183`](https://github.com/HKUDS/LightRAG/tree/327d183106dff0c96daa05f2235a98620db6ea8a) | 2026-11-16 / MIT | Python ≥3.11; Ollama support; Postgres supports the storage roles, but inspected [`PGGraphStorage`](https://github.com/HKUDS/LightRAG/blob/327d183106dff0c96daa05f2235a98620db6ea8a/lightrag/kg/postgres_impl.py) configures **Apache AGE**, an additional extension, not Hermione's existing relational graph alone. **I:** “Postgres supported” does not mean zero operational change. |
| [HippoRAG `d5c8329`](https://github.com/OSU-NLP-Group/HippoRAG/tree/d5c8329422e0a0b834a15874545cb6a74b4f9b26) | 2026-10-06 / MIT | README recommends Python 3.10 environment; OpenAI-compatible local endpoints and optional vLLM support; local Parquet embeddings by default. Heavy local model/embedding paths remain possible. **I:** No documented direct reuse of Hermione's relational schema; consider an offline retrieval comparator only. |

Pinned paper versions: EDC EMNLP 2024 proceedings; Zep `2501.13956v1` (2025-01-20); GraphRAG `2404.16130v2` (2025-02-19); LightRAG `2410.05779v3` (2025-04-28); HippoRAG 2 `2502.14802v2` (2025-06-19). KAG abstract/landing page and repository were inspected; no exact KAG paper-version claim is made. SHACL validation and PROV provenance are conceptual references, not a recommendation to introduce RDF/OWL infrastructure.

## Proposed contracts and extension boundaries

This is a design, not existing Hermione API. Names are illustrative; no migration or package was created.

### 1. Evidence and representation are distinct

An `EvidenceVersion` identifies `(stream/connection scope, external object key, payload digest, observation revision)` plus receipt time, provider-effective time where available, immutable bytes or protected object reference, and normalization revision. Identical payloads are idempotent observations; changed payloads append history. Equality of content hashes across two source identities is not proof of one real event.

A `RepresentationVersion` derives from evidence: parsed field tree, original text, Docling structure or cleaned reader markdown. Each has its own digest and transform revision. `EvidenceAnchor` addresses a version and a JSON Pointer, byte/character interval, page/bounding box, or attachment part. Store offset units and an exact quote digest. If OCR/cleanup lacks a reliable reverse mapping, mark the anchor as representation-only; never pretend its offsets address original bytes. Display summaries can aid routing but cannot become the sole evidence for an exact amount or identifier.

### 2. Multi-label routing is a first-class result

Route per item or evidence region to **zero or more** content classes. `commerce.order`, `travel.correspondence` and `logistics.delivery_notice` can coexist in one email; classes should describe semantic facets, not mutually exclusive mailbox folders. A class can occur in email, PDF, note or provider JSON.

```python
ClassificationResult(
    evidence_version_id, representation_version_id,
    router_revision, registry_revision, input_coverage,
    memberships=[Membership(class_id, schema_revision,
        state="present|absent|unknown|conflicted",
        score=None, score_semantics="uncalibrated_model_score",
        supporting_anchor_ids=[], contradicting_anchor_ids=[])],
    unknown_regions=[], error_code=None,
)
```

“Absent” requires evaluated sufficient evidence; an unrun class is `unknown`. Timeout/malformed JSON is an execution failure, not negative classification. `unknown` keeps the document searchable and queues possible class discovery/review. Conflicting labels are preserved; mutual-exclusion rules must identify whether they apply to the same event at overlapping valid time. “Cancellation notice” and “booking correspondence” are compatible; a confirmed and cancelled status at the same instant is a claim conflict, not necessarily a classification conflict.

Use explicit class definitions, examples/counterexamples and class-independent candidate retrieval of relevant definitions as the registry grows. A single model may produce multi-label output; separate specialist routers are optional, not required. Provider JSON may yield deterministic typed evidence through its schema mapping, but the generic router consumes that typed envelope rather than testing provider names. Record which memberships were deterministic versus inferred.

Store raw scores with their meanings. Do not multiply a self-reported class score, extraction score and match score into a “probability”. A calibrated match probability requires held-out, relation-specific labels, clear candidate population, reliability curves/Brier score and precision/coverage at the actual acceptance threshold. Split by source template, merchant/property/project and time to avoid near-duplicate leakage. Until then, expose rule evidence, unknowns and ranked proposals. Majority agreement is not calibration.

A registry/router/schema revision creates a new classification run. Re-extract only affected classes and descendants; keep earlier runs addressable. Removal of a class invalidates derived active projections but preserves history and manual decisions for conflict review. Unrelated classes continue working when one extractor fails.

### 3. Classes are explicit, reviewable code contracts

```python
ClassSpec(
    id="travel.correspondence", revision="1",
    definition="Correspondence asserting details of a travel reservation",
    input_views={"text", "field_tree"},
    output_schema=BookingClaimsV1,       # typed nullable fields, units, roles
    extractor=extract_booking_claims,   # evidence bundle -> ExtractionResult
    validators=(anchors_exist, booking_time_rules),
    association_builders={"describes_reservation", "references_scoped_id"},
    budget=Budget(max_input_bytes=..., max_calls=..., timeout=...),
)
```

`ExtractionResult` contains `complete|partial|unknown|failed`, mentions, claims, unresolved fields and warnings. Each field/claim carries anchors, original lexical value, normalized typed value, schema/extractor/prompt/model revisions, observed model identity when available, coverage and validation results. Null means unknown; extraction must not fill missing currency, account identity or event time from a plausible guess.

Class extractors can combine exact field mapping, parsers and a shared structured-output model adapter. They must return the same claim contract and cannot persist entities or links directly. Common facets (party mention, scoped reference, time interval, quantity) are extracted once per evidence/contract revision and reused, avoiding duplicated model pipelines for overlapping classes. Class-specific units and meaning remain explicit: an authorization amount and a settlement amount are different predicates.

The initial registry is a static, reviewed Python composition root plus serializable manifests/schema hashes. No runtime package discovery, executable manifest strings or arbitrary import-path configuration. At startup, validate unique IDs, schema references, predicate argument types, builder dependencies and version compatibility. A class module has no database session, provider credential or unrestricted network capability; it receives a bounded read-only evidence/candidate interface. Shared engine policy, not an extractor, decides publication.

### 4. Objects, mentions, claims and relationships must not collapse together

| Proposed object | Meaning and lifecycle |
|---|---|
| Evidence / representation version | Immutable observed input and its derived views. Source deletion/access restrictions can tombstone access while retaining safe lineage; retention policy still needs a product decision. |
| Mention | A source-local reference to something, with anchors and candidate identities. Several identical names can refer to different objects; several mentions can resolve to one. |
| Canonical entity | Stable identity of a party, account, location, project, instrument or artifact. Explicit scoped IDs/curation can establish identity. Attributes are claims, not silently overwritten strings. |
| Canonical event | Identity of a booking, order, posting, delivery, release or movement, separate from observations describing it. Role bindings connect entities/events. “Same merchant/date/amount” is not an event key. |
| Extracted claim | An attributed assertion: subject candidate, predicate, typed object/value, polarity/modality, valid-time interval, evidence anchors and extraction provenance. Contradictory claims coexist. |
| Association proposal | Typed relation/hyperedge candidate over objects/claims; candidate-generation revision, feature evidence, hard checks, score semantics, competing candidates and input versions. Not automatically true. |
| Decision | Append-only acceptance/rejection/correction by user or explicit policy, reason, superseded decision and idempotency key. Manual choices survive ordinary reruns. |
| Confirmed/derived relation | A projection of eligible decisions and supported derivations. Carries decision/claim dependencies, rule revision and active/superseded/contested status. Confirmation is an attribution and review state, not metaphysical certainty. |

Use valid time (“when this assertion applies”) and transaction/knowledge time (“when Hermione knew this version”). Unknown time stays unknown; do not use email receipt time as purchase/booking date. A later cancellation can change current validity without making the earlier confirmation false. A correction of an erroneous amount creates a new claim and supersession decision; it does not rewrite old evidence. Retractions and contradictions remain queryable as of either time axis.

Postgres can represent a typed `knowledge_object` identity supertable with FK-backed subtype rows, plus evidence, mentions, claims, proposal arguments, decisions and dependency tables. Predicate definitions constrain endpoint types and cardinality. This is preferable to unchecked `(object_type, arbitrary_id)` strings. Flexible JSONB can hold versioned proposed fields, but validated financial projections need typed exact amount/currency/account columns and transactional constraints. Keep `Entity` compatibility through explicit mapping until a separately reviewed migration; do not reuse its name/type uniqueness to identify postings.

### 5. Builders separate candidate generation, scoring and decisions

```python
AssociationSpec(
    id="commerce.paid_by", revision="1",
    inputs={"order": "commerce.order", "posting": "finance.account_posting"},
    predicate="paid_by",
    blocker=ScopedReferenceOrCounterpartyTimeBlock(...),
    scorer=VersionedFeatureScorer(...),
    validators=(ExactCurrency(), ExactAllocationConservation(), ...),
    assignment=CapacityPolicy(...),
    publication=ReviewUnlessValidatedPolicy(...),
)
```

The shared engine executes the declared stages:

1. **Generate candidates.** Union scoped reference indexes, known party/account identity, event-time windows and optional lexical/vector blocks. Preserve why each candidate was included. Blocking is a recall optimization, not a decision. Measure blocking recall independently; cap/timeout means incomplete candidate coverage, so uniqueness cannot justify auto-acceptance.
2. **Compare/score.** Keep raw field comparisons and explanation codes. Use exact rules initially; a Fellegi–Sunter or learned pair model can later replace scoring behind the same interface. Duplicate evidence from one origin must not accumulate as independent corroboration. Correlated name/descriptor/embedding fields require careful model estimation.
3. **Enforce hard validity.** Reject impossible typed endpoints, proven identity disagreement, incompatible units/currency or invalid allocations. Missing facts yield unresolved, not invented equality. Store failures for review explanations.
4. **Select a compatible set.** Resolve connected candidate components under declared role capacities, negative decisions and locked manual choices; include an unmatched option. One-to-one matching is only one policy. `same_entity`, `supports`, `paid_by`, `funds` and `references` have different semantics; never union-find all associations into identity clusters.
5. **Publish conditionally.** Compare evidence/registry/decision generations in a short transaction. If changed, retain the run as stale and recompute; do not overwrite a newer manual decision. Automatic publication needs a separately validated policy, not merely the highest score.

Many-to-many associations require an event/hyperedge or allocation rows: an order can have several charges, a payment can cover several orders, and a release includes many issues. A graph of pairwise similarities cannot alone represent the conservation equation. Use exact integer/Decimal allocation variables and explicit residuals; ambiguous subset sums remain unresolved. Apply capacity constraints to economic roles, not a universal “one link per document” rule. The tiny spike exercises only one-to-one builders and a separate conservation validator.

Keep a reverse dependency index and unresolved-key subscriptions. A late document, alias change or corrected amount invalidates affected claims/proposals and derived relations; revisit both old and new blocking keys and connected assignment components. Use canonical IDs plus versions for idempotency, not model-generated text. A stable result key includes input version set, class/schema/extractor/builder revision and decision generation. Persist queue scheduling with observation changes; never hold a database transaction across inference. If time windows expire, schedule the corresponding recomputation explicitly.

A manual rejection is a durable negative pair/role constraint. A corrected decision appends a superseding event; replay uses the latest applicable decision. Proven source-identity replacement can redirect IDs with history. Unproven replacement must not silently inherit old approvals/rejections. If fresh evidence makes a manual association numerically impossible, preserve the user's decision history but mark the active relation contested/ineligible for exact totals; require a new decision or corrected facts. User review cannot turn USD into EUR through an override flag.

## Extension demonstration and cross-class examples

| Class family | Inputs and output facts | Builders and validators | What changes when added |
|---|---|---|---|
| Commerce + postings | Email/PDF order claims; provider-normalized account posting observations; Privacy instrument activity. Order may have seller-scoped ID, totals and currency; posting has account-scoped identity, exact signed value and status. | `paid_by`, `attributed_to`, `funded_by`, `movement_leg`; exact monetary conservation, account identity and lifecycle validators. | Class schemas/extractors, builder specs and domain projection/validators; source adapter only for genuinely new acquisition. No semantic branch in engine. |
| Travel | Email, PDF itinerary or note can mention booking, stay, traveler, property, confirmation ID, local dates/timezones and cancellation policy. | `describes_reservation`, `part_of_itinerary`, `supersedes_claim`; property/traveler identity, date intervals and scoped booking reference. Shared `references_scoped_id` and `supports_claim`. | New class and predicate specs plus extractor fixtures. Reuse evidence, classification, candidate, review and temporal infrastructure unchanged. |
| Engineering | GitHub/Jira normalized content, release markdown and email can mention issue, PR, release and repository-scoped identifiers. | `includes_issue`, `implements`, `released_in`, `references_scoped_id`; repository/project namespaces, explicit reference and release-time rules. | New schema/extractor/builder registration. Source kind does not decide whether an email can reference an issue. |

A hotel email can be both commerce order evidence and travel correspondence. Its booking claim links to an itinerary; its order claim links to a posting. A PDF and email can describe the same booking without becoming one source record. An engineering conference booking can refer to a project mentioned in release documents through a shared party/project mention, without merging booking and release events.

The external spike adds the travel and engineering association specifications as six-field manifest entries consumed by exactly the same engine file hash. This demonstrates the small typed association boundary, not that new production extractors, ontology design or schema migrations cost six fields. Its labels/fields are simulated; real extension acceptance requires source-grounded extraction fixtures and no source/domain checks in engine code.

## Finance invariants belong to the finance classes, not the orchestrator

Provider normalization may know Teller/Privacy details; semantic classes and builders know posting/order/movement meanings. The engine knows neither brand nor financial account type.

- **Exact values:** A money value stores integer minor units plus currency/exponent (or a single specified exact Decimal convention), original lexical value and anchor. Do not assume two decimals; do not round a model's invented precision into correctness. Financial class validators check sign semantics, currency, allocation sums, residuals and allowed status. Database constraints and transaction locks enforce the accepted projection as well. Shared orchestration simply runs the declared validators and respects failures.
- **Identity:** Provider account/object IDs are scoped by connection/environment. Reconnection and overlapping feeds require explicit identity mapping. Last-four, institution name and a shared descriptor are candidates, not account identity. A bank account, card instrument and merchant are distinct types.
- **Lifecycle:** Preserve pending and posted observations. Teller documents date shifts and occasional replacement transaction IDs; the replacement association is a separate proposal if identity is not explicit. Never deduplicate two equal charges because they are near in time. Retain disappearance as an observation gap, not a fabricated refund. [Teller transaction contract](https://teller.io/docs/api/account/transactions/).
- **Transfers:** Two account postings remain two legs of one movement. Same-currency exact opposite signed amounts plus compatible account identities are necessary for a simple transfer, not sufficient proof. Fees need explicit extra legs/claims; FX needs both original currencies and evidenced conversion, not a loose numeric tolerance. Partial legs are visible until reconciled.
- **Privacy:** Its schema distinguishes authorization/settlement, merchant-currency amounts, events and funding entries. Model these as instrument/funding observations, not another bank posting by default. Funding references do not independently prove account identity or a one-to-one debit. Batched funding may require several allocations; unresolved Privacy activity stays visible but outside account-posting totals. [Privacy transaction schema](https://developers.privacy.com/docs/transactions).
- **Split/refund ambiguity:** USD 60 + USD 40 can explain USD 100 only when provenance and roles support that allocation; another pair may sum equally. An order total can include tax, shipping, gift credit, deposits or a later refund. Each is a typed claim/role. Exact arithmetic is a necessary guard; event identity and completeness still need evidence.

Conceptual revision to the finance-first draft: replace a standalone receipt/transfer matching pipeline with shared observations → multi-label classes → claims → typed proposals → decisions → projections. Keep account/posting and allocation projections strongly typed; do not demote them to generic text. Move matching lifecycle, negative decisions, citation/history and stale-job logic to common services. Domain modules retain exact amount rules and economic-role semantics. Introduce Teller/Privacy only after the multi-domain contracts pass their gates; the coordinator owns edits to that draft.

## Query, citation, API and Activity implications

Proposed shared services: `classify_evidence`, `extract_claims`, `propose_associations`, `review_association`, `get_claim_history` and `query_knowledge`. API/MCP remain thin adapters. Structured query must filter classes, predicate/roles, decision state, event time, knowledge time, source coverage and conflicts. Totals use deterministic queries over eligible typed projections, never LLM arithmetic over chunks.

A claim citation should identify claim revision, evidence/representation version, anchor(s), field path/page, quote and derivation chain. It must distinguish “source said”, “user confirmed” and “derived by rule”. Extend current citations compatibly with optional structured evidence or a tagged citation union in a separately reviewed API change; current clients can retain a parent document anchor, but it cannot imply exact field verification. A projected posting document is a search view mapped to an existing object, never a second posting.

Keep document readiness separate from enrichment coverage. Activity should show classification, extraction, proposal building, validation and publication outcomes, with counts for abstentions, partial evidence, conflicts, stale runs and pending review. New keys belong in the existing allowlists. Safe operational errors omit prompt/raw provider payloads. Durable decision history belongs in transactional domain records even when Activity retention expires or a telemetry write fails.

## Failure examples and remaining uncertainty

- **Unique-candidate fallacy:** An email and unrelated USD 25 posting share merchant/date; no alternative is currently ingested. The assignment spike accepted this false link. More aggressive assignment does not fix missing source coverage.
- **Temporal collapse:** A “booking cancelled” email arrives after the stay. Receipt time and effective time differ; replacing all “confirmed” facts loses the historical answer.
- **Ontology collapse:** Open extraction aligns “funded” with “paid for”; Privacy funding and purchase are counted twice. Mapping definitions must preserve roles and have counterexamples.
- **Evidence laundering:** An LLM-cleaned email changes a total; extraction cites only cleaned markdown and appears grounded. Original/derived anchor separation is necessary.
- **False certainty from syntax:** JSON Schema/SHACL accepts an amount and matching span, but the span is a quoted old invoice or a refund. Entailment, polarity and temporal scope still matter.
- **Correction race:** A worker proposes a link while the user rejects it. Without generation checks, retry resurrects the rejected association.

Unknowns include actual local-model field/anchor accuracy, class routing recall, calibration under source shift, blocking recall on incomplete feeds, ontology extension cost, manual-review burden, multilingual/OCR handling, long-document chunk reconciliation, graph retrieval benefit and PostgreSQL concurrency/performance at representative volumes. The selected research model is not the proposed production extraction model. No framework, local model, provider API, live database, production corpus or learned linkage model was executed in this task.

## Phased decision gates

| Gate | Evidence required | Decision |
|---|---|---|
| 0. Research + cheap contracts | Read actual seams, primary-source comparison, synthetic held-out families, exact-value and replay checks, honest limitations. | Completed by this report/spike. Does not authorize core adoption. Soft auto-acceptance failed the spike's zero-false-accept gate. |
| 1. Real extraction comparison, isolated | Pre-register new text/JSON/PDF fixtures and gold anchors; compare one pinned local model under schema-guided and open-then-align extraction using identical evidence budgets. Measure field/anchor precision, routing recall, abstention, exact-value errors, latency, peak memory and model calls. Include unrelated class addition. | Requires coordinator-approved runtime/assets/budget first. No model downloads or calls made here. |
| 2. Linkage and lifecycle | Compare exact rules against pinned Splink/learned scoring at matched false-accept risk on larger independently labeled families. Measure blocking recall separately; retain unmatched cases. Test temporal correction and stale publication with real isolated transactional storage. | No new production dependency unless it improves useful coverage at the agreed risk bound and fits operations. Small zero-error fixtures are insufficient evidence. |
| 3. Shadow integration proposal | A separate reviewed plan for immutable evidence, class contracts, transactional proposals/decisions and citations; finance plus travel/engineering contract tests; bounded Procrastinate work and Activity. | Explicit approval before src/schema/dependency changes. Existing retrieval/document flow remains usable during shadow evaluation. |
| 4. Class-by-class publication | Human-reviewed outcomes, versioned thresholds/policies, negative-match durability, invariant/concurrency tests and reviewer workload; financial projections excluded from totals while contested. | Promote narrow verified rules before soft matches. Revalidate after model/schema/source changes; retain rollback to prior projections. |
| 5. Retrieval experiment | Real questions that hybrid search cannot answer; compare existing RRF with optional graph expansion/community summaries using the same source-backed evidence. | Add a retrieval framework/store/process only for demonstrated benefit. |

Suggested next **unrun** bounded experiment: 24 tuning and 48 locked test evidence items across commerce, travel and engineering, one already-available approved local model pinned by digest, two extraction methods, maximum 4 calls/item/method (576 calls total), one concurrency slot, hard two-hour wall-time stop and no external paid inference. Use an isolated environment and newly generated fixtures; authorize any install or weights separately. For a first linkage-only follow-up, use pinned Splink in a separate venv and synthetic structured fixtures, no database service or model, with a 10-minute run cap after installation approval. Those are proposals, not consumed budgets.

No universal-best or state-of-the-art accuracy conclusion follows from this report. The recommendation is a staged, inspectable architecture that permits alternatives to compete without letting extraction output become truth by default.
