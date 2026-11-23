# Local knowledge extraction spike — resource-blocked execution

Date: 2026-11-17. **Outcome: failed/incomplete; production NO-GO.** Two bounded attempts encountered host memory-pressure warnings before returning model predictions. The authorized resume completed a prepared runner and deterministic checks, but did not complete the requested real classification/extraction comparison. There was **one dispatched local generation request, zero completed generation responses, zero classifier predictions, and zero held-out model predictions**. No accuracy claim about any candidate follows.

Orca reports `projection.provider.model = gpt-6-astra` for execution dispatch `ctx_7bb2247cf0e3`, task `task_c770c2d41d5d`. Astra authored/inspected the experiment; it was not an evaluated local classifier or extractor. The previous research dispatch is separate. No helper agents were used.

## Actual preflight and two bounded attempts

| Observation | Recorded result |
| --- | --- |
| Host | Apple silicon macOS; 25,769,803,776 bytes RAM (24 GiB); approximately 253 GiB free disk |
| Initial shared VM workload | 8,101.12 MiB swap used; 541,181 16-KiB compressor pages (~8.26 GiB); existing virtualization/browser/IDE workload |
| Initial pressure | Level 1/normal; `memory_pressure -Q` reported 46% system-wide free, not 46% idle physical RAM |
| Ollama | Server 0.30.7; initially no resident model |
| Retained runtime | Python 3.12.10; Torch 2.15.0, Transformers 5.23.0, Laya 0.4.32, GLiNER2 2.1.0, Strands-decider 0.3.0, psutil 7.2.2 |
| Artifact verification | All 36 files in the existing provisioning receipt matched SHA-256 and size, including Strands' pinned Qwen base |
| First attempt: Laya | Nice 10, CPU, configured two intra-op/one inter-op threads; supervisor stopped imports before checkpoint initialization or prediction |
| Laya stop | Pressure 2 at 0.005/1.016/2.026 seconds; SIGTERM and reap, exit −15; 2.035 seconds elapsed |
| Laya resource observation | Sampled child peak RSS 312,164,352 bytes (~298 MiB); no measured swap increase during attempt |
| Resume baseline | Five level-1 samples at two-second intervals; swap stable 8,528.19 MiB; current pins matched and Ollama residency empty |
| Resumed request | `qwen3.5:4b`, schema capability probe, `tune-00-0`, started 17:48:39 UTC; JSON schema, `think: false`, 4,096 context, 700 output tokens, two CPU threads, temperature zero |
| Resumed stop | Pressure 2 at 3.221/3.755/4.292 seconds; owned HTTP process terminated/reaped at 4.294 seconds; no response body returned |
| Final state | Ollama residency empty; identities unchanged; no owned inference subprocess remains; `STOP.json` prevents further runner calls |

The guards retain 8-GiB candidate RSS and 512-MiB additional-swap limits. **Measurement caveat:** the HTTP monitor sampled every 0.5 seconds and stopped after three warning samples spanning 1.071 seconds, earlier than the initial classifier supervisor's one-second cadence. This was a more conservative stop, not evidence of three whole seconds of warning. The exact executed code and samples are preserved; no retry was made to correct its cadence. A future runner review must make the pressure duration explicit and consistent.

The HTTP monitor's maximum observed RSS was 55,508,992 bytes among its child and processes whose names contain `ollama`. Coverage of the actual model runner/Metal allocation was not established, so **this is not a loaded-model RSS measurement** and cannot demonstrate that Qwen fits the cap. No cold/warm model latency, successful structured-output support, loaded peak memory or concurrent-workload acceptability was established. The two owned attempts consumed 6.329 seconds combined; the prepared global budget conservatively includes the paused interval from the first attempt and was not reset on resume. Only 1/576 generation calls was dispatched; 0 completed.

Host causation is not established. Laya's first sample was already at warning level, and other workloads could affect the Qwen attempt. Warning subsided later without this task stopping an application. The original checkpoint incorrectly described the earlier post-check inventory as empty: it actually contained unrelated `llama3.2:3b` and `nomic-embed-text` models. That error is corrected here; neither was loaded or unloaded by this task. They expired naturally before resume. No app/backend/Ollama restart or explicit model-unload call occurred.

Coordinator notifications: initial resource escalation `msg_91b5e99488cd`; resume authorization `msg_1862f53aa7a8`; renewed warning escalation `msg_0d490a9dfe3c`; sampling/RSS caveat `msg_a6b159ff88e3`. No repeated retry loop or lowered RSS/swap threshold followed.

## Identities and unavailable candidates

| Candidate | Verified identity |
| --- | --- |
| `qwen3.5:4b` | Q4_K_M; digest `2a654d98e6fba55d452b7043684e9b57a947e393bbffa62485a7aac05ee4eefd` |
| `gemma3:4b` | Q4_K_M; digest `a2af6cc3eb7fa8be8504abaf9b04e88f17a119ec3f04a3addf55f92841195f5a` |
| `llama3.2:3b` | Q4_K_M; digest `a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72` |
| Laya | `convaiinnovations/laya` at `85cc74ddae6109077ebe2853a9b3077fb6606a78` |
| GLiNER2.5-Decide | `fastino/GLiNER2.5-Decide` at `9d1bfb848cd16d93ee56ccbc59cd92bf0f284d90` |
| Strands | `216d1ccb46a9e9b036eb9187b248db98480f77d4`; Qwen base `b1485b2fa6dfa1287294f269f5fb618e03d52d7c` |

Before/resume/final Ollama inventories retained identical cached digests. `ode:latest` was inventoried but not selected. The existing environment/cache was reused, not provisioned or modified. CPU native scores and Metal GGUF execution cannot be universally ranked from these attempts.

The [official Nimble documentation](https://ollama.com/library/nimble) describes native token-scored decisions through `/v1/systemone`, compatible with TypeSafe's Jev API. Nimble can select allowed answers, not generate arbitrary field JSON or source quotes. Its documented runtime prompt limit is 8,192 tokens despite the larger catalog context listing. Independent answers need consistency checks; confidence concentration is not calibrated correctness. Jev itself was not executed locally or remotely, and documented benchmark results are not local observations.

Actual loopback `POST /v1/systemone` on server 0.30.7 returned HTTP 404 and literal `404 page not found`. The [public registry manifest](https://registry.ollama.ai/v2/library/nimble/manifests/latest) and small metadata blobs resolved on 2026-11-17 to:

- Manifest SHA-256 `6aa3fde96874d5d9f03306e795016e232610aaa5f19efcb107bf9311c712ccd9`.
- Default `nimble:9b-q8_0`, GGUF Q8_0, declared 9.0B; weight digest `sha256:15d64cb733d619b7cd85b81973f3fae7d2d0387f0cb3931bd265623f4dabbc6f`, **9,527,503,648 bytes (8.87 GiB)**.
- Config `sha256:581ae4f3455d4d22b235d52470c5962868b67a661940570c25d8ddc0fffff227` declares **`requires: 0.40.4`**.
- License blob `sha256:f0ac3b9a7f8ea3320216058b2fd36cb594b0239a4f622835a5e9011c9385abff` declares Apache-2.0 for Bespoke adapter and Qwen3.5-9B base, with base revision `c202236235762e1c871ad0ccb60c8ee5ba337b9a`. It does not specify an immutable adapter-source commit; the fused delivered artifact is content-pinned above.

Transfer/disk would be ~9.53 GB plus overhead. Fully resident weights alone exceed the candidate RSS budget; 10–12 GiB practical RAM is a planning estimate, not a measurement. **Provisioning proposal was to defer:** a compatible runtime and resource budget need separate approval before any pinned native probe. The coordinator received this checkpoint before any pull as `msg_37ec5969ca19`. No weights, SDK or runtime upgrade was downloaded; no restart, hosted Jev call or ordinary-chat substitution occurred.

## Frozen protocol and authorized amendment

Fixtures are newly authored provisional synthetic data, **not human-reviewed, blind or representative**, and are not the previous sixteen resolver families. There are **24 tuning items/12 families and 48 test items/24 disjoint scenario/name families**. Related evidence within each family is correlated; item count is not independent sample size. Gold contains 174 non-null tuning fields and 357 test fields.

Three registered classes span unrelated domains: `finance.event` distinguishes order/posting roles and exact amount/currency; `travel.booking` preserves location/traveler scope; `engineering.change` preserves version/repository scope. A hotel item is multi-label finance plus travel. The earlier promotional/urgent/reply/informational rubric is neither imported nor used.

Email/plain text and synthetic provider JSON are separate source kinds. Acquisition/normalization is represented only by fixture-authoring adapters; no real stream handler or provider acquisition was tested. Cases include missing amounts/attachments, truncated evidence, repeated same-price purchases, currency/scope/version conflicts, unique unrelated candidates, opaque URL tokens, quoted old facts, negation, cancellations, status changes, prompt attacks, unknown prose and delayed evidence. Tuning includes USD, JPY and three-decimal BHD. Gold spans use literal Unicode-codepoint intervals. IDs, split separation and every span passed deterministic checks.

No PDF was generated/acquired/parsed. The retained interpreter lacks `reportlab`, `pypdf` and `fitz`; no install was requested. PDF/OCR and same-class PDF/email equivalence remain explicit untested acquisition gates.

Original `policy.json`/`FROZEN.json` and all fixtures remain intact. Before **any** prediction, the coordinator authorized a versioned correction to the finance-only generation-selection subset. `policy-v2.json`, `FROZEN-v2.json` and `policy-amendment.json` select six tuning rows, two per domain: `tune-00-0`, `tune-01-1`, `tune-04-0`, `tune-05-1`, `tune-08-0`, `tune-09-1`. No held-out fixture, gold or outcome-dependent rule changed. The cold probe would count once in selection; repetitions are excluded from quality and included in call counts. No generator, router, threshold or extraction method was selected.

| Frozen artifact | SHA-256 |
| --- | --- |
| Classes | `bca080ee21775dcb54b998f1deb6b69e4b524b1b01bda0f85cf6007334328461` |
| Fixtures | `ca1066e7a602311909c0874cf135074e2ddfd841232fa96b7905a55569d4ae5b` |
| Families | `3ba53a7c0238bd08f2b203c4519dd9351a3b8573f806035fcea79c69fd984293` |
| Original policy | `20fc66c00c1dd05361f455f4a35f26c0a37af77dfa585b18ef2635f75503e3de` |
| Amended policy | `2540d416623f5811f0175789e7bab6955c0ee26ef5c7b909418987663d92318e` |

Prepared protocol, **not completed measurements**:

- Laya A/B native temperature-scaled probabilities and GLiNER per-binary-head softmax remain distinct score semantics. A 0.3/0.5/0.7 threshold grid uses tuning micro-F2 only, with fixed ties, no transferred email threshold/temperature and explicit incomplete-context unknowns. Native confidence is not correctness; no majority-vote validation is used.
- Qwen versus Gemma selection uses stratified tuning exact-field F1, failure count, then latency. Actual schema/thinking support remains unverified because the sole Qwen request returned nothing. Cached capability labels are not runtime validation.
- Schema extraction plus verification versus open facts plus class alignment have identical source/two-call/1,400-output-token budgets, 4,096 context, temperature zero and no repairs. The original source accompanies the second call. Oracle-class runs and actual routed runs have separate outputs; routing misses remain in full denominators.
- Metrics cover field precision/recall, amount/currency/date/ID/status and unrelated-domain exactness, literal grounding versus semantic correctness, schema failures, unsupported/wrong facts, abstention, latency/resources and source kind. Quote matches and valid JSON cannot establish truth. Polarity/temporal scoring remains a narrow synthetic current-status comparison, not general entailment.
- Both association methods use the same declared roles, scope/date blocking, exact invariants and status eligibility. The baseline requires unique scoped references; separate hand-weighted assignment uses score/exclusion margins. Gold-field and extracted-field outputs are separate; margins are not probabilities. Many-to-many inference and durable lifecycle are not implemented.
- Global bounds stay 576 generation calls, 120 seconds/request, 15 minutes/classifier candidate, two-hour inference wall budget, one model/process at a time, no hosted fixture inference.

The independent generation/selection/scoring runner was completed as prepared code before the probe. Eight deterministic tests passed: malformed outputs, duplicate-claim matching, quote-versus-value distinction, unknown-route coverage, currency constraint, absent-row denominators and stratified selection. Fixture/registry checks also passed. This is narrow contract verification, **not full operational validation**: the cadence/RSS issues above need review before reuse; successful multi-stage/model-selection/routed execution remains unrun.

## Complete denominators and separate gold-only results

| Measurement | Completed / planned | Actual outcome |
| --- | --- | --- |
| Laya classification | 0/72 items | One process startup, stopped before predictions |
| GLiNER classification | 0/72 items | Unattempted after resource gate |
| Nimble classification | 0/72 if feasible | Native endpoint/resource unavailable |
| Strands | 0 | Artifacts verified; inference not scheduled |
| Generation selection | 0/12 selection calls | One Qwen cold capability call dispatched/aborted; no completed result |
| Oracle schema extraction | 0/72 items | All 24 tune/48 test rows unattempted |
| Oracle open→align extraction | 0/72 items | All 24 tune/48 test rows unattempted |
| Classifier-routed extraction | 0/72 items | No router or method selected |
| Real extracted-field association | 0/36 families | No model-driven link result |

`unattempted.jsonl` enumerates each row/stage; `outcome.json` records actual call completion. Zero-attempt metric placeholders in `results.json` preserve denominators and are **not zero-accuracy estimates**. No calibration, representative precision or model ranking is available.

The separate **gold-field deterministic** held-out association diagnostic has nine expected positive links. Exact-reference baseline accepted 9 correct/0 false; assignment accepted 9 correct/**4 false**, with zero declared hard-constraint violations for both. Blocking found 9/9 gold positives. The assignment's 69.2% precision (9/13) is a result of this tiny authored fixture distribution, not measured extracted-field performance or a deployment estimate. Zero false links on the baseline's nine accepted gold pairs cannot establish production safety. Missing identifiers and incomplete candidate sets still defeat heuristic identity assumptions.

The generic engine accepted the engineering class as one seven-key manifest entry with zero shared-engine edits. This demonstrates only registration of schemas/extractor instructions and association specifications. It does not measure production extension effort, acquisition, storage, class-specific validation engineering or review usability. Manual decision/retraction persistence, actual delayed scheduling, concurrency and general allocation remain unrun.

## Preserved evidence, side effects and next gate

All executable code, fixtures and results remain in:

`/private/tmp/hermione-local-knowledge-spike-ELzlJrLi`

| Artifact | Evidence |
| --- | --- |
| `preflight.json`, `inventories.jsonl`, final inventories | Actual metadata, 36 artifact-hash matches, loopback identities/residency |
| `FROZEN*.json`, `policy*.json`, fixtures/classes/families | Original freeze plus explicitly authorized pre-prediction amendment |
| `runner-freeze-before-predictions.json` | Exact code hashes before resumed request |
| `laya-choice-resources.json`, process log | First owned process stop |
| `baselines.jsonl`, `calls.jsonl`, `raw-generation.jsonl`, `STOP.json` | Five normal baseline samples, exact synthetic request/prompt hash, aborted response and sampled pressure |
| `engine.py`, `prompts.py`, `classify.py`, `run_generation.py`, `http_call.py`, `score.py` | Isolated prepared adapters, generic registry/association engine and generation/scoring runner |
| `check_contracts.py`, `test_runner.py`, gold diagnostics | Deterministic checks, explicitly separate from model measurements |
| `unattempted.jsonl`, `outcome.json`, `results.json` | Full denominators and failed/incomplete outcome |
| `worker-provenance.json` | Astra selection reported by Orca for this dispatch only |
| `*initial-checkpoint*` files | Original checkpoint archive/manifest preserved without rewriting history |

Final `artifact-manifest.json` hashes the files; `evidence.tar.gz` is **97,928 bytes**, SHA-256:

```text
75e8d2d99304c036f639b76e194173269a0fc6170f0a487ff1c80849c35652ea
```

The archive contains code, synthetic inputs, raw errors, rules/prompts, pinned identities and per-row placeholders, not weights or environment packages. Verify its manifest before replay and preserve it before temporary-directory cleanup. Do not regenerate held-out fixtures after inspection. The exact generation command was the retained Python interpreter with `run_generation.py probe`, under `nice -n 10` and `PYTHONDONTWRITEBYTECODE=1`; the command log and scripts retain details. Deterministic checks can run offline without loading models. The STOP latch intentionally prevents immediate inference replay.

Only this new repository report was created/updated. Existing source, web, scripts, migrations, dependencies, settings, roadmap and prior research/plan files were untouched. No database, personal corpus or credentials were read; no live financial API, commit/push, package/weight install, hosted fixture inference, app/provider/backend restart or explicit model unload occurred. Only public metadata was downloaded. Owned child processes were terminated/reaped; cached weights and unrelated workloads were retained. Temporary evidence is preserved, not deleted.

**Recommendation: retain the generic registry experiment as a proposed boundary, but do not adopt a classifier, extractor or association policy from this run.** A limited follow-up needs a resource window or isolated execution host that permits a successful cold/warm probe, reviewed process/Metal accounting and consistent pressure sampling before batches. No new runtime, model download, memory-limit increase or core integration is authorized by this report. Nimble needs a separate compatible-runtime/resource decision. After actual inference succeeds, independent human-reviewed examples, representative calibration/coverage, workload measurements and a separately reviewed architecture remain production gates.
