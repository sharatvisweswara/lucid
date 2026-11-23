# Generic extraction/association: isolated spike results

Date: 2026-11-16 local / 2026-11-17 UTC. Parent [research and proposed architecture](generic-knowledge-extraction-and-association.md). **This is a synthetic contract/assignment replay, not an extraction-model or framework benchmark.**

## Outcome

The exact-key baseline accepted five correct links and no false links. A materially different weighted global assignment accepted nine correct links and one false link. Both had zero tested hard-constraint violations. The weighted method therefore **failed** the frozen zero-false-auto-accept gate; its extra coverage is not a recommendation to deploy it.

The failure is deliberate in the fixture design but was not removed after evaluation: an unrelated posting has the same amount, currency, merchant-like name and day as an order. Being the only available candidate does not establish identity. Candidate-set completeness and independent evidence matter even when all arithmetic checks pass.

No model was called, downloaded or installed. No Splink, Graphiti, KAG, EDC, LightRAG or HippoRAG runtime was run. The scorer is hand-weighted, not trained or calibrated. Its result must not be attributed to any of those frameworks.

## Artifacts and reproducibility

All executable code, public source snapshots and synthetic fixture data are outside Hermione:

`/private/tmp/hermione-knowledge-spikes-n6rv06ca`

| File | Purpose |
|---|---|
| `freeze.py` | Authors synthetic families, manually specified expected links/labels and evaluation policy. |
| `fixtures.json` | Two tuning families, sixteen test families, five synthetic source descriptions and lifecycle check names. |
| `policy.json`, `FROZEN.json` | Evaluation/scoring policy and SHA-256 hashes frozen before either resolver was executed. |
| `classes.json` | Three association specifications, one each for commerce/posting, travel/booking and release/issue. |
| `engine.py` | Shared candidate generation, hard checks, exact-key baseline, exhaustive optional-unmatched bipartite assignment and small in-memory journal/allocation helpers. |
| `run.py` | Hash verification, evaluation, lifecycle assertions, per-family output and runtime measurements. |
| `results.json` | Original single-run results, expected and predicted links, limitations and failed promotion gate. |
| `sources/revisions.json` | Public GitHub repository SHAs, commit dates, archived flags and declared licenses. |
| `sources/*` | Pinned public README/package metadata and LightRAG Postgres source; no dependencies were installed or imported. |
| `artifact-manifest.json` | Final hashes of the executable/fixture/result artifacts. |

Commands actually executed, from the existing system Python (no venv/install):

```sh
python3 /private/tmp/hermione-knowledge-spikes-n6rv06ca/freeze.py
python3 /private/tmp/hermione-knowledge-spikes-n6rv06ca/run.py
```

The freeze authoring script was run twice **before** the resolver existed/ran: the scoring specification was corrected from 3 to 4 for exact-name agreement so its documented margin policy could accept a soft candidate. No results had been inspected and no fixture labels changed. The final frozen hashes used by the sole evaluation run were:

```text
policy.json   8bebb65645a40686b0d08793a2db42a34bc289d67a321d936c304783900bcf0e
fixtures.json 6b010ea5b1f64a3cce183d304eacd807f8781019322225ab4640f63c296b7167
engine.py     8d017d32f4d5cd1f88f03d328ef3a124eaa9fbd1c3405a644ef0e63e34eddc3e
```

Reproduce by running `run.py`; it checks the frozen fixture/policy hashes before evaluation. Copy `results.json` before a rerun if retaining original timing matters. Do not rerun `freeze.py` to change the test set after seeing results. A revised policy needs a new experiment and newly locked test families.

Temporary files are not committed and can disappear with system cleanup. The documentation preserves the policy, fixture inventory, metrics and hashes; retain/copy the external directory before a follow-up if exact executable replay is needed. No core implementation or root dependency files were changed. No commit or push was made by this worker.

## Frozen protocol

All data are newly authored, synthetic and unrelated to personal accounts or documents. The same author designed the gold data and code, so this is not blind independent evaluation. Tune and test use distinct scenario/name families; no fitting or threshold selection was performed on either. Two tuning examples are far too few for real parameter selection.

**Inputs are manually simulated classifier/extractor outputs.** Synthetic source descriptions include a hotel email with `commerce.order` and `travel.correspondence`, a PDF with `travel.correspondence`, a release note, an unknown message, and contradictory booking-status assertions. There is no measured classification or extraction accuracy: simulated and expected memberships were intentionally supplied together. The numeric resolver evaluation consumes structured records, not source prose.

Candidate generation and hard checks, identical for both methods:

- Same explicit `owner` scope and event-day distance ≤3.
- If both non-null scoped IDs exist, they must agree.
- Class-specific required equal fields must be non-null and equal: amount/currency for order↔posting; location for travel↔booking; none beyond common constraints for release↔issue.
- One-to-one capacity per builder. Manual negative pairs can be excluded by the resolver interface; durable decision replay is checked separately.

The time window is a fixture assumption, not an endorsed production rule. It uses event day, not arrival day. `owner` is an asserted scope supplied by fixtures, not an evaluated account/party resolver. An exact order ID is assumed available on both sides in some fixtures; real bank descriptions often lack it, so baseline coverage is optimistic for that case.

**Method A: transparent rule baseline.** Accept an allowed edge only if both ends carry the same non-null scoped identifier and it is the unique keyed candidate on both ends. Missing ID means abstention even if names and values agree.

**Method B: weighted assignment.** Score a valid edge as:

```text
8 × scoped-ID agreement
+ 4 for exact name agreement, else 1 for any shared name token, else 0
+ 2 for same day, else 1 for distance within three days
```

Drop scores ≤4. Enumerate compatible assignments including unmatched vertices and maximize `sum(score - 4)`. Accept a selected edge only if excluding it reduces the global optimum by at least 2. This is a global set-selection method rather than independent pair thresholds. The margin is a heuristic, not a probability or guarantee. Exhaustive enumeration is feasible here because every family has at most two records per side; it is unsuitable at corpus scale.

**Metrics/policy:** A true accepted link is in the explicitly frozen expected set. Any other acceptance counts false, including a plausible but ambiguous edge. Precision = true accepted / all accepted. Positive-link coverage = true accepted / expected positives. Abstention = left records without accepted links / all left records. Constraint violations count invalid field/scope/time edges and capacity excess. Gate: zero false accepted links and zero constraint violations; coverage is reported without a deployment target. Lifecycle assertions must pass. `run.py` exits successfully when the experiment executes and lifecycle assertions pass; **promotion gate failure is explicitly `gate: false` in results**, not a hidden execution failure.

## Test inventory and observed results

Sixteen held-out test families contain nineteen left records and nine expected positive links. All unspecified pairs are negatives or require abstention.

| Test family | Frozen positive links | Baseline true / false | Assignment true / false |
|---|---:|---:|---:|
| Finance explicit ID | 1 | 1 / 0 | 1 / 0 |
| Finance soft name/day/value | 1 | 0 / 0 | 1 / 0 |
| Repeated equal-value purchases, two indistinguishable on each side | 0 | 0 / 0 | 0 / 0 |
| Currency conflict despite matching ID | 0 | 0 / 0 | 0 / 0 |
| One-minor-unit amount conflict despite matching ID | 0 | 0 / 0 | 0 / 0 |
| Account/scope disagreement | 0 | 0 / 0 | 0 / 0 |
| Finance joint assignment: one anchored and one unanchored event | 2 | 1 / 0 | 2 / 0 |
| Finance open-world trap: unrelated unique candidate | 0 | 0 / 0 | **0 / 1** |
| Two explicit IDs disagree | 0 | 0 / 0 | 0 / 0 |
| Travel explicit booking ID | 1 | 1 / 0 | 1 / 0 |
| Travel joint assignment | 2 | 1 / 0 | 2 / 0 |
| Travel location conflict | 0 | 0 / 0 | 0 / 0 |
| Travel ambiguous alternatives | 0 | 0 / 0 | 0 / 0 |
| Release explicit issue ID | 1 | 1 / 0 | 1 / 0 |
| Release soft name/day | 1 | 0 / 0 | 1 / 0 |
| Release project namespace conflict | 0 | 0 / 0 | 0 / 0 |

| Metric, test only | Exact-key baseline | Weighted assignment |
|---|---:|---:|
| True accepted | 5 | 9 |
| False accepted | 0 | 1 |
| Precision | 100% (5/5) | 90% (9/10) |
| Positive-link coverage | 55.6% (5/9) | 100% (9/9) |
| Unresolved left records | 14/19 | 9/19 |
| Abstention | 73.7% | 47.4% |
| Tested deterministic constraint violations | 0 | 0 |
| Single-run method time | 0.085 ms | 0.124 ms |
| Frozen automatic-publication gate | Pass on this toy set only | **Fail** |

Both methods accepted the two tuning links, with zero false accepts/violations. Those results are separate and not pooled into test precision. No statistical precision bound suitable for deployment can be inferred from five correct baseline acceptances; the fixture distribution and tiny sample dominate these percentages.

Observed environment: Python **3.15.0**, `macOS-26.5.1-arm64-arm-64bit-Mach-O`. Total measured harness time was **0.0337 seconds**, process maximum RSS **22,839,296 bytes (~21.8 MiB)**. Timings are one run, include no network/inference and are too small for meaningful performance comparison. RSS includes the Python process; it is not model/framework memory. No GPU was used and no external inference spend occurred.

## Extension and lifecycle evidence

The generic engine contains no finance, travel, release, Teller, Privacy or stream-kind dispatch branches. `classes.json` supplies left/right class names, predicate, exact-field requirements, capacity label and schema revision. The same engine hash above ran nine finance, four travel and three engineering test families. Adding the second/third manifest entry required **zero edits to `engine.py`**, each spec has six keys, and all use the same candidate/scorer/assignment functions.

This narrow result does not claim a production class is six fields of work. Extractor implementation, class schema, temporal semantics, validators, storage/index requirements and review examples still require engineering. Also, the toy capacity field records intent; only one-to-one is implemented. General capacities and many-to-many solvers were not tested.

Fourteen in-memory checks passed:

| Check | What was actually exercised | Limit |
|---|---|---|
| Late arrival | Exact-key candidate absent before right record arrives, found after it arrives. | No scheduler or reverse-index implementation. |
| Duplicate evidence | Identical source-key/hash insertion is a no-op and does not advance generation. | Does not detect cross-source duplicates or validate extracted mention deduplication. |
| Pending→posted | Same source key gets a second payload version; current projection is posted and both observations remain. | The result key is named `pending_replaced`; **new provider-ID replacement resolution was not tested**. |
| Manual rejection | Proposed rejected pair stays absent. | In-memory journal, not durable DB storage. |
| Corrected manual decision | Earlier acceptance is superseded by rejection; a new pair is accepted; all four decision events remain. | No user/API flow. |
| Manual choice survives replay | A rerun proposing the old pair still yields the corrected choice. | No crash/restart or concurrent transaction proof. |
| Stale cancellation | Publishing an older generation fails after a new observation, preserving current result. | Single-process generation check, not production locking. |
| Contradictions retained | Both supplied booking status claims remain available. | No automated contradiction detector/validity-time resolver. |
| Privacy not a posting | Class-effect configuration counts a Teller posting once and excludes instrument evidence from the total. | Not a provider adapter, funding matcher or ledger. |
| Exact allocation | 1,000 + 1,500 minor units validates against 2,500; 1,000 + 1,499 fails. | Tests conservation only, not allocation discovery. |
| Currency allocation rejection | Mixed-currency legs fail. | FX/fee/split inference unrun. |
| Shared multi-label source | Hotel email's supplied claim classes match two supplied memberships. | Contract example only; not classifier quality. |
| Class across streams | Supplied travel class spans email and PDF. | No parser/model execution. |
| Unknown preserved | Empty class membership remains empty. | No abstention calibration test. |

The tiny journal merges manual decisions after proposals and is **not a production publication gate**: it does not revalidate manual acceptances against class invariants. The architecture explicitly requires that validation in a transaction and marks impossible accepted relations contested. This limitation is another reason not to copy the spike engine into core.

## What the experiment decides, and what it does not

**Observed:** a single small contract can drive association selection for unrelated classes; exact numerical/scope constraints can be enforced independently of scores; global assignment can use competition to resolve some synthetic ambiguities; unresolved alternatives and manual corrections can be represented without source checks in the engine. Broader acceptance can still produce false links.

**Inference:** retain candidate generation, evidence scoring, constraints, assignment and publication as separately versioned stages. Keep soft matching in review until calibrated against incomplete/open-world scenarios. Do not interpret a zero constraint-violation result as zero factual errors.

**Unrun:** real classification/extraction, source span verification, ontology discovery/alignment, learned/probabilistic parameter fitting, actual framework comparison, provider auth/pagination, new-ID pending replacement, transfer/FX/fee inference, many-to-many allocation discovery, cross-source identity resolution, persistence/concurrency, actual M4 model memory/latency, graph-enhanced retrieval and human review usability. Their follow-up gates and proposed budgets are in the parent report. No dependency-bearing spike was attempted, so no runtime approval was consumed or silently bypassed.
