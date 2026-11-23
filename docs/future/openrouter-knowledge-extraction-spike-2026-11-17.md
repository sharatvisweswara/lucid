# OpenRouter extraction spike — corrected contract and held-out results

Updated 2026-11-17 local time (execution evidence uses UTC). **V3 executed the bounded hosted experiment; production promotion remains NO-GO.** This is synthetic-only hosted inference, not a successful local-model test. All previous failures and their unchanged artifacts remain preserved. No Hermione core, application provider, database, dependency, roadmap or runtime configuration was changed.

Decision clarification, 2026-11-20: the result supports a **supervised pilot**,
with all new associations reviewed before factual publication. The NO-GO applies
to automatic factual use of inferred associations and an unreviewed rollout,
not to continuing development behind that boundary. See the
[supervised-pilot plan](../plans/generic-knowledge-supervised-pilot.md). Original
execution evidence and quality results below remain unchanged.

Both oracle methods completed 72/72 rows, including all 48 held-out rows; the hosted classifier completed 72/72. All 48 held-out routing outcomes were processed (44 real extraction outputs, 2 unknown routes, 2 empty routes); only 3/24 tuning routing outputs completed. The **576-call ceiling stopped dispatch before call 577**, leaving 21 tuning routing rows explicitly unattempted. Held-out oracle exact fields were 357/357 for both methods; hosted-routed fields were 351/357, and class recall was 46/47. Strict associations accepted 9 true/0 false links; assignment accepted 9 true/4 false from oracle fields and 9 true/3 false from routed fields. The latter reduction reflects abstention, not a better association rule.

Orca reports `agent=codex/gpt-6-astra` for dispatch `ctx_ad6774db7351`, task `task_4424cbdda87f`; see `worker-provenance-v3.json`. Astra authored/inspected the experiment and is not an evaluated inference model or cost comparator. No numeric effort was inferred and no helper agents were used.

## What changed, and what the old failure actually measured

The prior recovery had **108 successful HTTP/schema responses**, not zero predictions. Both methods processed all 24 tuning rows, but each rejected 16 rows for `undeclared_field:version`. Auditing all 48 final tuning outputs found 32 contract-invalid outputs and 22 outputs with source-absent quotes, all in `version`; every request retained its full original source. The transport schema admitted a global union of fields while the validator required class-specific fields. The SYSTEM registry also exposed extractor metadata `revision: v1`; returned claims copied `version=v1` with fabricated quote `revision: v1`, and omitted explicit source fields. The verifier sometimes repeated that contamination.

This is direct evidence of a **prompt/schema/validator mismatch plus returned source-grounding errors**. It does not establish a single causal mechanism: metadata removal, required fields and class-specific schemas changed together. The old 16–17% recall measured the entire faulty pipeline after row rejection, not isolated model capability. The old conditional 100% schema-method precision discarded rejected raw claims and must not be described as hallucination-free output. Those outputs and scores were neither repaired nor relabeled.

Coordinator message `msg_8bc2f2e32ca9` explicitly authorized a versioned, tuning-only contract repair and at most two compatibility probes, carrying forward **110 requests, $0.5515776200 reservations, $0.1000277 reported costs and two unknown-billing failures**. V3 removes metadata from extraction instructions and generates class-specific schemas from the unchanged registry, with every declared field required but nullable. Quotes are required strings; missing fields use null/empty quote. No finance/travel/engineering branch was added to shared orchestration or association code. Undeclared fields still invalidate the entire row; no offending-field deletion launders output into a correct result.

Classifier `uniqueItems` was removed from the wire schema while duplicate labels remain invalid under local validation. The old HTTP 400 body had discarded diagnostic prose, so its exact cause remains unknown; keyword incompatibility is a hypothesis. A bounded standard `error.message` is now retained after key/token/account-identifier redaction, never raw upstream metadata or headers. V3 classifier compatibility passed, but this combined change is not an isolated causal test of `uniqueItems`.

Both additional compatibility probes succeeded: call 111 returned all 8 finance fields with literal source quotes, and call 112 returned the expected hosted class. They count once in their subsequent arms, cost/reservation totals, and the two-probe ceiling. Checkpoint `msg_f2b4a476e507` reported diagnosis, freeze, endpoint costs and first corrected success before continuation. No later prompt/schema/selection changes used held-out outputs.

## Evidence integrity and frozen protocol

External evidence directory:

`/private/tmp/hermione-openrouter-knowledge-spike-v3-hrp6q8lq`

The original local archive SHA-256 remains `75e8d2d99304c036f639b76e194173269a0fc6170f0a487ff1c80849c35652ea`; original fixture/policy freezes and manifest entries verify. The recovery archive remains `f1b0083c5b56cc5958e35b33ba8e55cefe266658870c0bf692c6b289a8a37ae2`, and all recovery manifest entries verify inside `prior-recovery/`. STOP records, earlier code, raw outputs, gold and reports are unmodified. Original failed-local and first-hosted histories remain nested under that preserved copy.

V3 pre-inference freeze SHA-256: `f0587254f1bc9f47fdf85854fdc04579ce9d1763cf58c381d608aadc5a167eb0`. Model/method selection freeze: `1dd1224a58ccabbfa10d8e6e7c0caaafa8eba5c47373be83c7e2edfe9d0d4cd9`. The supplement's descriptive per-class and gold-aware review metrics were frozen before held-out inference and do not select or repair outputs. Final verification checks every frozen hash, request/response pairing, reserved spend, successful output schema/identity/usage and held-out start after selection.

The unchanged 24 tuning rows/12 families and 48 held-out rows/24 disjoint families contain 174/357 non-null gold fields. They are same-author, provisional synthetic fixtures, **not independently human-reviewed, blind, representative or independent item-level samples**. Sources include email/plain text and synthetic provider JSON; money/currency precision, reference/date/scope conflicts, old quoted facts, prompt attacks, negation, cancellation, unknowns and multi-label cases remain intact. No PDF/OCR acquisition or real provider normalization was tested.

Each method receives the same full source and two calls capped at 700 output tokens each. Schema extraction then verification competes with open extraction then alignment; the second call sees source and an explicitly untrusted draft. The classifier cap is 160. Temperature 0, seed 1729, reasoning disabled; reasoning output, if any, still consumes the output reservation. Oracle-class requests receive class membership but never expected field values, anchor spans or association gold. The separate hosted classifier receives the generic registry and source; no local classifier or Laya/Nimble measurement is implied.

## Providers, privacy, budgets and observed costs

Both models deliberately use **`parasail/fp8`**, with `only=order=["parasail/fp8"]`, `require_parameters=true`, `data_collection="deny"`, `allow_fallbacks=false` and frozen endpoint price ceilings. Public endpoint metadata advertised required parameters and the public ZDR catalog reported `safety_retention=false`. This is observed catalog/routing policy, not independent provider auditing. [Routing](https://openrouter.ai/docs/guides/routing/provider-selection), [structured outputs](https://openrouter.ai/docs/guides/features/structured-outputs), [ZDR catalog](https://openrouter.ai/api/v1/endpoints/zdr).

| Requested model | Endpoint input/output USD per million | Allowed dated canonical identifier |
|---|---:|---|
| `qwen/qwen3.6-35b-a3b` |0.10 /0.90|`qwen/qwen3.6-35b-a3b-20260415`|
| `qwen/qwen3.5-397b-a17b` |0.50 /3.60|`qwen/qwen3.5-397b-a17b-20260216`|

The larger endpoint costs more than the catalog headline 0.45/3.00; reservations use endpoint rates. Snapshots with UTC retrieval date are preserved in `catalog-v3/`. Every successful response must identify Parasail and the requested alias or frozen canonical identifier. Request IDs and any supplied fingerprint are saved. A model slug does not pin immutable remote weights, and returned provider name alone does not independently attest an endpoint tag. [Small endpoint](https://openrouter.ai/api/v1/models/qwen/qwen3.6-35b-a3b/endpoints), [large endpoint](https://openrouter.ai/api/v1/models/qwen/qwen3.5-397b-a17b/endpoints).

Every request reserves serialized UTF-8 body bytes+1024 input tokens (reject above 16384), output cap+32 boundary tokens, and 10% price margin. Maximum allowed extraction reservations are $0.00252692/$0.01190992 for the smaller/larger endpoints. Reservations are fsynced before sending and never refunded, including failed/ambiguous requests. At most one paid request is in flight, no redirects or network retries, no model/provider fallback. Missing/unbounded usage, identity/privacy/credential failures stop globally; ordinary input/provider HTTP failures are retained without retry and can leave a stage unknown instead of preventing independent oracle evaluation. Reasoning and usage accounting follow [OpenRouter's documentation](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens).

Hard cumulative bounds remain **$3 total reserved spend, 576 calls, 120 seconds/request and two hours active execution**. Per the coordinator's explicit active-time amendment, the original hosted execution is conservatively rounded up to 1440 seconds, all current-dispatch elapsed time is included, and overnight inactivity is excluded; prior calls/spend are never reset. Work priority is retuning, both held-out oracle methods, classification, held-out routing, then tuning routing until a cap. This predeclared priority can leave routing rows unattempted; all 72 rows remain in denominators.

| Cumulative measurement | Observed |
|---|---|
| Requests reserved / responses persisted | 576 / 576 |
| V3 requests / successful responses | 466 / 462 |
| Reported billed inference cost | $0.2223186 |
| Requests with unknown billing | 2 |
| Reservations retained, never refunded | $1.1062772600 / $3 |
| Prompt / completion / reasoning tokens | 271116 / 128072 / 0 |
| Active execution at final scoring | 46.27 minutes / 120 |
| Measured cumulative request wall time | 1182.920 seconds |
| Peak lightweight client RSS | 125419520 bytes |

Reported cost excludes unknown charges, credit-purchase fees and author/supervisor costs; it is not a known final account total. Reserved spend bounds the experiment. Client RSS is not remote-model memory. No local Torch/model loading or flawed host-pressure gate was used. Only the named `.env` key was parsed inertly inside the request client; no credentials were printed, placed on argv or archived, and `.env` was unchanged. No personal corpus data was sent.

## Actual model and method results

Both candidates were rerun on the same six stratified tuning rows (two per domain). No unavailable model was silently substituted.

| Candidate | Exact field F1 | Grounded correct / predicted | Failures | Reported six-call cost |
|---|---|---|---|---|
| qwen/qwen3.6-35b-a3b | 100.00% | 43/43 | 0 | $0.0014137 |
| qwen/qwen3.5-397b-a17b | 100.00% | 43/43 | 0 | $0.0058724 |

The predeclared F1/grounding/failure/cost ranking selected **qwen/qwen3.6-35b-a3b**. Both methods then scored174/174 exact fields on all 24 tuning rows; the fixed method-order tie selected **schema**. These simple synthetic tuning results do not establish broader superiority. Hosted classification was independently fixed to Qwen3.6 before V3 inference, not selected from held-out data.

| Split / arm | Processed row outcomes / rows | Exact / predicted / gold | Precision | Recall | F1 | JSON-schema-valid | Wrong/unmatched fields |
|---|---|---|---|---|---|---|---|
| tune / schema | 24/24 | 174/174/174 | 100.00% | 100.00% | 100.00% | 24 | 0 |
| tune / open_align | 24/24 | 174/174/174 | 100.00% | 100.00% | 100.00% | 24 | 0 |
| tune / routed | 3/24 | 24/24/174 | 100.00% | 13.79% | 24.24% | 3 | 0 |
| test / schema | 48/48 | 357/357/357 | 100.00% | 100.00% | 100.00% | 48 | 0 |
| test / open_align | 48/48 | 357/357/357 | 100.00% | 100.00% | 100.00% | 48 | 0 |
| test / routed | 48/48 | 351/351/357 | 100.00% | 98.32% | 99.15% | 44 | 0 |

`routed` uses real hosted classifications and the selected extraction method; oracle results never stand in for routing results. Unattempted rows contribute missing gold fields to full-denominator recall, and their placeholders are not zero-accuracy measurements of an executed model. `row-statuses.json` preserves 216 row/arm statuses. Unknown/empty routes and truncations remain distinguishable in raw classification/result evidence.

| Classifier split | Correct / predicted / gold memberships | Precision | Recall | Unknown / rows | Gold fields lost to routing |
|---|---|---|---|---|---|
| tune | 24/24/24 | 100.00% | 100.00% | 0/24 | 0 |
| test | 46/46/47 | 100.00% | 97.87% | 2/48 | 6 |

Held-out exact-field counts (correct/gold; names and roles also remain in overall field metrics):

| Field | Schema → verify | Open → align | Hosted-routed |
|---|---|---|---|
| amount | 17/17 | 17/17 | 17/17 |
| currency | 18/18 | 18/18 | 18/18 |
| date | 50/50 | 50/50 | 49/50 |
| ref | 40/40 | 40/40 | 40/40 |
| status | 50/50 | 50/50 | 49/50 |
| location | 18/18 | 18/18 | 18/18 |
| version | 14/14 | 14/14 | 13/14 |
| scope | 50/50 | 50/50 | 49/50 |

| Held-out arm | Literal quotes / predicted | Anchor-overlap fields | Exact scope/date/status claims | Two-call median seconds | Gold-aware review rows |
|---|---|---|---|---|---|
| schema | 357/357 | 338 | 50/50 | 3.792 | 0 |
| open_align | 357/357 | 338 | 50/51 | 5.203 | 0 |
| routed | 351/351 | 333 | 49/49 | 4.127 | 4 |

Four held-out **open-extraction first calls** reached the 700-token cap and returned incomplete/invalid JSON (`test-00-0`, `test-00-1`, `test-02-1`, `test-15-0`). Their already-budgeted alignment calls recovered final fields from the original source; these are recorded stage failures, not extra repair calls. Final field accuracy does not erase those failures. Open→align also emitted one extra all-null finance claim on `test-06-0`; it contributes no positive fields, so field precision and the gold-aware field review proxy do not penalize it. Exact fields are therefore not equivalent to perfect claim output.

The held-out anchor audit found 19 non-overlapping field anchors per oracle method. The frozen fixture authoring code used `text.rfind(value)`, so an anchor can point to the last matching substring in a different field/claim—for example finance reference `LF-700` points inside later travel reference `HOT-LF-700`, and role `release` can point inside status `released`. The returned field-specific quotes are literal source spans, but the gold-anchor overlap score is confounded by this labeling defect. **No gold spans, fixtures or scores were changed after inspection.** `heldout-inspection.json` retains all discrepancies and the unmatched all-null claim. Independent semantic anchor labeling remains a required future gate.

Literal quote matches and JSON validity do not prove entailment, event identity, polarity or time. Scope/date/status exactness is a narrow synthetic proxy, not a general semantic verifier. Unsupported/wrong includes duplicates/unmatched claims; it is not independently adjudicated hallucination. The added gold-aware review proxy counts omissions, wrong fields, nonliteral quotes and failed/missing rows using gold that an operator would not have; it is a diagnostic, not an operational review policy or measured reviewer time. The original output-only flag proxy is preserved separately. Per-class and source-kind breakdowns remain in `supplement.json`/`results.json`.

## Association results and promotion decision

Both association algorithms use the unchanged class-declared roles, scope/date blocking, exact invariants and status eligibility. Strict baseline requires a unique scoped reference; the separate hand-weighted assignment uses score/exclusion margins, which are not calibrated probabilities. No auto-adoption follows from either method.

| Held-out input | Method | True / false accepted | Gold positives | Blocking recall | Constraint violations |
|---|---|---|---|---|---|
| gold | baseline | 9 / 0 | 9 | 100.00% | 0 |
| gold | assignment | 9 / 4 | 9 | 100.00% | 0 |
| schema | baseline | 9 / 0 | 9 | 100.00% | 0 |
| schema | assignment | 9 / 4 | 9 | 100.00% | 0 |
| open_align | baseline | 9 / 0 | 9 | 100.00% | 0 |
| open_align | assignment | 9 / 4 | 9 | 100.00% | 0 |
| routed | baseline | 9 / 0 | 9 | 100.00% | 0 |
| routed | assignment | 9 / 3 | 9 | 100.00% | 0 |

The oracle assignment false links occur in the unrelated-unique finance, opaque-artifact travel, coincidental-version engineering and truncated-reference engineering families. Routing abstains on the last, leaving the first three false links. Each input arm has one family with nonunique valid candidate nodes (`Locked-finance-repeat_price`); explicit candidate sets and false link endpoints are in `association-audit.json`. Unmatched left records also include intended negative cases and must not all be called ambiguity.

Gold-field associations are a deterministic diagnostic, not model performance. Real extraction associations use only returned fields; gold mapping is used offline solely for scoring links. Zero false strict-baseline links on a tiny synthetic sample do not establish production safety. Soft assignment's false accepts despite valid hard constraints retain the zero-false-auto-accept **NO-GO**. Blocking coverage, abstention and ambiguous alternatives are saved per family; missing/unattempted families remain in the 24-family held-out denominator.

Adding engineering remains a registry-only change with zero shared-engine branches. Negative/manual decisions, corrections, stale publication and replay remain the preserved 14 deterministic in-memory lifecycle checks only—not database durability, scheduling or concurrency measurements. Cached local classifiers remain a proposed routing option; no new local measurements exist.

## Reproduction, limitations and remaining work

`commands-v3.txt` records exact commands. `replay_tests.py` recreates the 110-record preflight state in an owned disposable temporary directory and reruns 24 offline tests without altering execution ledgers or making inference calls. Tests cover reservation/call/time limits, secret/error redaction, no retry/redirect/fallback, model/provider/usage mismatch, unsupported schema, per-class contracts, metadata exclusion, multi-label schema generation, source-only requests and routed-miss denominators. Fixture/anchor/extension checks also passed. `verify_final.py` checks execution evidence and freezes. Preflight assertions were not passed off as model quality.

The archive contains synthetic requests/raw outputs/errors, provider/model/request IDs, usage/reservation ledgers, frozen code/prompts/policies/schemas/catalog metadata, all fixtures and gold, prior histories, selection files, full denominators, scoring outputs and exact commands. It contains no model weights, environment packages, `.env` or Authorization header values. Preserve the private tmp directory/archive before system cleanup. No inference replay is implied or authorized by the reproducibility commands; paid replay must retain the cumulative caps and freezes.

Remaining promotion gates: independent human-reviewed representative examples; longer/unstructured and multilingual documents; PDF/OCR/parser coverage; calibration and distribution-shift tests; semantic polarity/time evaluation; allocation/many-to-many identity; measured reviewer workload; durable manual decisions and stale/concurrent publication; and a separately reviewed integration plan. The current synthetic held-out test set is now used and cannot support further tuning followed by a claim of fresh held-out evaluation. Nothing here enables cloud processing of real emails, documents, transactions or production traffic.

All owned clients have been closed and completed subprocesses reaped. Only this repository report was edited by this dispatch; prior unrelated working-tree changes remain untouched. No commits, merges, pushes, model downloads, database calls, application/Ollama restarts or unloads occurred.

Final evidence archive: `/private/tmp/hermione-openrouter-knowledge-spike-v3-hrp6q8lq/evidence-v3.tar.gz`, **1,987,869 bytes**, SHA-256 **`9fc2a568dd28af5aca14a51344b394ef695e2d095587636af85af485e32a7459`**. All **237 manifest entries** were verified against archive contents; the archived report excludes this self-referential archive locator.
