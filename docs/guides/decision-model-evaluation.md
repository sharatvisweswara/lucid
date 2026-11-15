# Decision-model evaluation

S1 screening evidence, recorded 2026-11-14. **No-go for automatic production
model selection.** The harness runs real local models, but the labels are
provisional synthetic assumptions and concurrent capture/chat performance has
not been established. The current M4 Mac was selected as the server on
2026-11-15. Keep the current admission classifier authoritative. The user
approved an optional shadow ensemble on 2026-11-15 to gather evidence with one
or multiple deciders, majority voting and explicit ties/unknowns. This approval
does not turn the original synthetic screening into production quality evidence.
The active scope and acceptance criteria remain in
[the server decision plan](../plans/server-decision-models.md).

## What is evaluated

The standalone evaluator lives in [`scripts/decision_eval/`](../../scripts/decision_eval/).
It asks four independent binary questions: promotional, urgent, needs reply, and
informational. All four may be true. Policy remains separate from model scores.

- `fixtures/screening.jsonl` contains **128 agent-authored synthetic messages**:
  64 scenario families with two related paraphrases each. There are 48 calibration
  messages in 24 families and 80 test messages in 40 different families. The
  effective independent sample is smaller than the message count.
- Every row records provenance, language, tags, four boolean-or-null targets, and
  a separate provisional `useful` assumption. Null means insufficient evidence
  or unresolved context. None of these labels is human-reviewed gold, personal
  preference truth, or evidence of representative production accuracy.
- Coverage includes newsletters, notifications, receipts, action requests,
  negation, withdrawn/quoted instructions, all-positive multilabel messages,
  prompt attacks, missing/encrypted/attachment-only content, long-message tails,
  and Spanish, French, German, Hindi, Japanese and mixed-language text.
- `make_fixtures.py` reproduces the data. The loader rejects duplicate IDs,
  duplicate complete input records and scenario families crossing splits.
  This does not establish semantic independence between different families.

The generation baseline uses the checkout's actual `_CLASSIFY_PROMPT`, JSON
cleanup, four-score semantics and 2,000-character body excerpt. Its self-reported
scores are **not calibrated probabilities**. Empty subject/body evidence and
failures are explicit unknown/error states in the harness; records identify
where the application would instead return four zeros. A `zeros` diagnostic
measures that failure value, and a simple English `keywords` classifier is a
second deterministic baseline. They are not probability estimators.

The evaluator extracts the current pure deny/allow/bulk helpers through Python
AST, avoiding application imports, configuration and database initialization.
It records the triage source hash. For task measurement it force-scores readable
fixtures, including rule matches; policy evaluation separately preserves deny →
allow → bulk → classifier order, `drop_bulk`, and `run_classifier`. Recorded
inference latency is not end-to-end ingest latency. This is an evaluation of
normalized fixture text, not a MIME acquisition or application admission test.

## Reproduce without changing application dependencies

Use Python 3.12 and the independent `pyproject.toml`/`uv.lock` under the harness:

```sh
uv sync --frozen --directory scripts/decision_eval --python 3.12
scripts/decision_eval/.venv/bin/python scripts/decision_eval/provision.py
```

The lock was resolved with `--exclude-newer 2026-11-15`, after checking upstream
versions. `--frozen` reuses it even if a local uv configuration has an earlier
cutoff. No root `pyproject.toml`, lock, application setting or global package
installation is required.

Provisioning is explicit and separate from evaluation. The initial pinned files
total **7,606,133,874 bytes** (about 7.08 GiB), below the 10 GB artifact budget,
including Strands' base weights. It excludes Laya's additional multilingual and
task-tuned checkpoints, executable Hub Python files, and upstream skill files.
It checks disk space, records SHA-256 checksums and uses the harness-owned
`.cache/hub`. Weights and virtual environments are ignored by Git. The committed
[`provision-receipt.json`](../../scripts/decision_eval/evidence/provision-receipt.json)
records the files actually downloaded. License metadata is not a redistribution
clearance; review base-model and runtime notices before packaging.

Run the self-contained checks, with a named isolated database environment:

```sh
TEST_DATABASE_URL=postgresql+psycopg://hermione:hermione@127.0.0.1:19432/hermione_decision_eval_s1_test \
  python3 -m unittest discover -s scripts/decision_eval -p 'test_*.py' -v
ruff check scripts/decision_eval
ruff format --check scripts/decision_eval
```

All 21 focused tests passed. These tests use stdlib `unittest`, do not load `tests/conftest.py`, and never
connect to or create a database. No application database or shared volume is
reset. They check null targets, abstention coverage, numeric/proper-score
boundaries, calibration/test isolation, representation-selection isolation,
rule precedence, excerpt coverage, endpoint restrictions and output validation.

A small real smoke uses four repeated requests, one per fresh process considered
first-use and three warm. It is not four independent quality examples:

```sh
scripts/decision_eval/.venv/bin/python scripts/decision_eval/evaluate.py run \
  --adapter strands --device cpu --smoke --out scripts/decision_eval/results/smoke-strands
```

For screening, run each command sequentially. `--adapter` accepts `strands`,
`laya`, `gliner`, `ollama`, `keywords` and `zeros`. Use `--style choice` for Laya's
alternate binary A/B representation, and a separate output directory:

```sh
nice -n 10 scripts/decision_eval/.venv/bin/python scripts/decision_eval/evaluate.py run \
  --adapter laya --style noul --out scripts/decision_eval/results/laya-noul
nice -n 10 scripts/decision_eval/.venv/bin/python scripts/decision_eval/evaluate.py run \
  --adapter laya --style choice --out scripts/decision_eval/results/laya-choice
scripts/decision_eval/.venv/bin/python scripts/decision_eval/select_representation.py \
  --noul scripts/decision_eval/results/laya-noul/predictions.jsonl \
  --choice scripts/decision_eval/results/laya-choice/predictions.jsonl \
  --out scripts/decision_eval/results/laya-selection.json
```

The representation criterion was declared before the full Laya runs: lowest
unweighted mean **raw calibration-only** binary log loss across the four labels,
requiring identical successful calibration ID coverage, both classes and at
least ten scored targets per label; ties retain native `noul`. Selection does
not read test labels or test summaries. The recorded choice is A/B: calibration
mean loss **0.52439**, versus **0.54403** for native `noul`.
[`laya-selection.json`](../../scripts/decision_eval/evidence/laya-selection.json)
freezes the criterion, calibration IDs, losses and protocol hash. Both
representations remain visible; a better native held-out policy result does not
change the calibration-selected representation.

The Ollama adapter permits explicit HTTP loopback addresses only, prohibits
redirects/proxies, checks the requested model is already cached and supports an
expected digest. It never pulls a missing generation model:

```sh
nice -n 10 scripts/decision_eval/.venv/bin/python scripts/decision_eval/evaluate.py run \
  --adapter ollama --endpoint http://127.0.0.1:11434 --model llama3.2:3b \
  --expected-digest a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72 \
  --pause-seconds 0.2 --out scripts/decision_eval/results/ollama
```

Evaluation sets Hub/Transformers offline flags, disables Hub telemetry, loads
pinned local snapshots and blocks Python socket connections outside literal
loopback addresses. There is no hosted model, provider credential lookup, silent
fallback, personal corpus submission or application mutation. This is a
process-level guard, not an operating-system network sandbox.

Default inference uses two CPU threads, one interop thread and one request at a
time. CPU or MPS must be explicit; the recorded candidate runs used CPU to leave
Metal available. Timeouts are 180 seconds for loading and 30 seconds per request,
with a 600-second run budget; failed or unattempted examples remain explicit
error/unavailable records. Failed runs exit nonzero. `--pause-seconds` yields
between requests without adding that delay to measured request latency.
A deployed worker still needs stronger process-level cancellation/resource limits.

Each run writes raw native scores/probabilities, logits when available, errors,
coverage, source/checkpoint/runtime identity, first/warm latency, sampled peak
process RSS, `calibration.json` and `report.json`. `score --runs <directories...>`
recomputes metrics from saved predictions without rerunning models. It records
prediction and scoring-code hashes. A corrected log-loss saturation bug was
exposed by the initial keyword run; the initial failure log and nonzero command
receipt are retained, the regression is tested, and the final baseline succeeded.

Compare complete runs over exactly the same fixture version and IDs, baseline
first:

```sh
scripts/decision_eval/.venv/bin/python scripts/decision_eval/evaluate.py compare \
  --runs scripts/decision_eval/results/ollama scripts/decision_eval/results/strands \
    scripts/decision_eval/results/laya-choice scripts/decision_eval/results/gliner \
  --out scripts/decision_eval/results/comparison.json
```

The comparison fits a temperature per label on calibration rows only using a
fixed grid. It then picks the lowest promotional threshold satisfying the
baseline's calibration false-quarantine bound. A 1.01 threshold means the model
never quarantines; it is not a qualifying operating point. Unknown predictions
go to `review`, never four negatives. Rule dispositions take precedence.
Missing/unknown target labels are excluded from proper scoring, and positive
capture includes abstentions in its denominator. Precision/conditional recall,
confusion counts, Brier score, log loss, reliability bins, ECE and abstention
coverage are available per label. Proper scores for heuristic/generative outputs
are diagnostics; they do not turn those scores into trustworthy probabilities.
The comparison also reports the intersection of successful test IDs so differing
coverage cannot be mistaken for quality gains.

Long messages retain character counts and omitted-body metadata. Candidates
abstain on omitted body evidence, Laya native truncation, and GLiNER's conservative
256-state-token budget; partial scores remain diagnostic. English Laya/GLiNER
checkpoints abstain on non-English fixture metadata. Strands additionally checks
state-plus-question tokens against its native window. Successful inference is
not a general out-of-distribution or missing-evidence detector: placeholder text
can still produce confident native scores, and unknown human targets remain null.

## Verified upstream artifacts and semantics

The exact Hub revisions/file inventories and PyPI version/license observations
are committed under `evidence/upstream-models.json` and `upstream-runtimes.json`.
Primary sources, checked 2026-11-14:

| Artifact | Pin | License declaration / output |
|---|---|---|
| [Strands 2B v1](https://huggingface.co/StrandsAgents/strands-decider-2B-qwen3.5-v1-2610/tree/216d1ccb46a9e9b036eb9187b248db98480f77d4) | `216d1ccb46a9e9b036eb9187b248db98480f77d4`; `strands-decider==0.3.0` | Apache-2.0; adapter + pointer head, native kind-temperature-scaled P(true) |
| [Qwen 2B base](https://huggingface.co/Qwen/Qwen3.5-2B-Base/tree/b1485b2fa6dfa1287294f269f5fb618e03d52d7c) | `b1485b2fa6dfa1287294f269f5fb618e03d52d7c` | Apache-2.0; Strands provenance pins this revision but says its training-time revision was inferred |
| [Laya English](https://huggingface.co/convaiinnovations/laya/tree/85cc74ddae6109077ebe2853a9b3077fb6606a78) | `85cc74ddae6109077ebe2853a9b3077fb6606a78`; `laya==0.4.32` | Apache-2.0; native temperatures, binary option distribution; default 512-token budget |
| [GLiNER2.5-Decide](https://huggingface.co/fastino/GLiNER2.5-Decide/tree/9d1bfb848cd16d93ee56ccbc59cd92bf0f284d90) | `9d1bfb848cd16d93ee56ccbc59cd92bf0f284d90`; `gliner2==2.1.0` | Apache-2.0; four independent binary heads, softmax of raw per-head yes/no logits, temperature 1 |

Runtime pins are PyTorch 2.15.0, Transformers 5.23.0, PEFT 0.21.3 and
huggingface-hub 2.4.0. The standalone lock pins transitives and wheel hashes.
Python was 3.12.10 and uv 0.12.23. The installed GLiNER runtime uses the
`ClassificationSchema`/`Classifier.score` API; each yes/no pair is normalized
within its own task, never across the four triage labels. Strands and Laya use
their reference typed-decision runtimes, not ordinary text generation or GGUF
conversions. No quantized/native-export fidelity claim is made.

Real logs retain the following upstream warnings: Laya clamps a shipped
`choice:11+` temperature outside its accepted range (our choices have two
options); GLiNER emits generic configuration model-type warnings while loading
through `AutoExtractor`; Strands uses the slower reference gated-delta kernel on
this CPU. Laya's model card explicitly warns of `noul` label sensitivity and weak
zero-shot generalization, which motivates the separately frozen representation
comparison. None of the upstream benchmark numbers is used as an acceptance gate.

## Recorded local results

The host was an Apple M4 Pro, 24 GiB unified RAM, 14 logical CPUs, macOS 26.5.1,
with about 288 GiB free before provisioning. Candidate runs used CPU with two
threads; Ollama 0.30.7 served an already-cached `llama3.2:3b` Q4_K_M model on Metal.
Its reported resident allocation before screening was 2,334,591,548 bytes, while
client-process RSS is measured separately. The baseline declares the
[Llama 3.2 Community License](https://huggingface.co/meta-llama/Llama-3.2-3B-Instruct/blob/main/LICENSE),
not Apache-2.0; `ollama-model.json` records the local license heading/hash and model metadata. Do not compare client RSS with a
candidate's complete in-process model memory.

These are different runtime representations: two-thread CPU reference Torch
decision models versus an already-resident Metal-backed Q4_K_M GGUF generation
model served over HTTP. Their observed local request times are useful deployment
diagnostics, **not a fair universal model speed ranking** or evidence isolating
architecture from backend, precision, residency, transport and input differences.
Total host/GPU peak memory was not measured. No production model selection is
made from this comparison.

| Run | Scored / 80 test messages | Warm p50 / p95 (ms) | Peak process RSS (GB) |
|---|---:|---:|---:|
| Ollama llama3.2:3b (warm endpoint) | 77 | 583.94 / 611.29 | 0.041 (client only) |
| Strands 2B, native yes/no | 73 | 835.21 / 940.18 | 6.299 |
| Laya A/B (calibration-selected) | 65 | 132.64 / 143.59 | 2.917 |
| Laya native yes/no (comparator) | 65 | 148.44 / 156.42 | 2.920 |
| GLiNER independent binary heads | 65 | 129.77 / 137.25 | 4.432 |
| Keywords (indicator) | 77 | 0.01 / 0.01 | 0.038 |
| Four zeros (diagnostic) | 77 | 0.00 / 0.00 | 0.038 |

All final full runs completed 128/128 records with no inference errors or
unavailable states. Unknowns are evidence/language coverage, not negative
labels. Latency samples include successfully scored warm requests across both
splits; comparison quality remains held-out only. The final Ollama timing is a
sequential rerun with a 0.2-second yield between requests. An earlier refresh
overlapped calibration-only diagnostics; its artifacts are retained in
`screen-ollama-overlap/` and excluded from this table.

| Candidate representation | Fresh processes | Startup p50 / p95 (ms) |
|---|---:|---:|
| Strands 2B, native yes/no | 3 | 14236 / 15617 |
| Laya A/B (calibration-selected) | 3 | 1711 / 1812 |
| Laya native yes/no (comparator) | 3 | 2907 / 12537 |
| GLiNER independent binary heads | 4 | 8518 / 11358 |

Startup means fresh Python process imports/model loading plus its first request,
with filesystem cache uncontrolled. These 3–4 samples are descriptive startup
percentiles, not robust tail estimates or an OS-cache-cleared cold benchmark.
Ollama server cold loading was not measured. Full-screening peak RSS is shown
above; the largest additional Strands option-order diagnostic reached about
10.44 GB RSS, so 6.30 GB is not a universal memory bound.

The baseline's calibration false-quarantine bound was **6/32 useful synthetic
messages (18.75%)**, entirely attributable to preserved bulk/auth/auto rules;
that rule mix differs from test. The temperature/threshold pairs selected only
from calibration were Strands `(0.25, 0.02)`, Laya A/B `(1, 0.80)`, native Laya
`(1, 0.86)` and GLiNER `(0.25, 0.40)`. On the held-out 50 provisionally useful
messages, the original baseline quarantined zero; Strands quarantined two,
selected Laya A/B three, native Laya zero, and GLiNER two. Two useful synthetic
messages were rejected by deny rules for every run; that is reported separately.
Thus matching the calibration bound did not establish a matched held-out risk.
Native Laya is not substituted after seeing that result.

Selected examples show why this remains screening: GLiNER and Strands often miss
informational alongside an actionable request; Laya assigns strong urgency to
some marketing; quoted/withdrawn instructions and missing context expose errors.
At raw threshold 0.5, conditional informational recall was 0.396 for Strands,
0.625 for selected Laya A/B, 0.100 for GLiNER and 0.360 for the generative baseline.
The rubric, phrasing and provisional labels need review before these figures can
be interpreted as task accuracy. The model input question explicitly separates a
real urgent issue from a sales deadline; the unchanged generative prompt is
narrower. This is a task-definition difference to review, not proof of superiority.

| Calibration-only order probe | Flips at 0.5 / 32 judgments | Largest score shift |
|---|---:|---:|
| laya binary choices | 1 / 32 | 0.2577 |
| gliner binary choices | 0 / 32 | 0.0364 |
| strands binary choices | 1 / 32 | 0.0573 |

These eight-message probes preserve yes/no meanings while reversing option
order, use calibration IDs only, and do not trigger prompt retuning. Strands is
compared as A/B choice in both probe runs because native `noul` has fixed option
order; its main screening remains native `noul`. The observed shifts are
sensitivity evidence, not a test-set improvement claim. See `option-order.json`
for exact IDs and probabilities.

Full per-label metrics, reliability bins, operating points, error IDs and raw
scores are in [`comparison.json`](../../scripts/decision_eval/evidence/comparison.json)
and the `screen-*/` artifacts. Commands and actual exit codes, including the
corrected initial numerical failure, are recorded in `batch-commands.json`,
`final-batch-commands.json` and `order-commands.json`. Model logs and the hardware
snapshot are retained. No synthetic aggregate “accuracy” leaderboard is presented.

## Remaining acceptance gates

1. Human-review the rubric and labels, replacing contradictory or ambiguous
   assumptions with explicit unknowns. Independently adjudicate family pairs and
   language coverage. Collect representative, consented observations before
   treating generic utility as capture preference. The 128 synthetic examples
   satisfy a screening size, not the plan's reviewed/representative-data gate.
2. Freeze revised prompts, representation, calibration and risk targets before a
   new untouched test set. Do not retune on these now-inspected 80 test messages.
3. Identify the supported server, then measure cold startup, steady memory,
   queueing and concurrent capture/embeddings/chat impact there. Mac CPU timing is
   not Linux/CUDA/MPS deployment acceptance. Three to four startup observations and tiny
   option-order probes do not establish robust p95s or resource budgets.
4. Choose no candidate until it improves the required quality/resource tradeoff
   at a measured matched false-quarantine rate with adequate coverage. The smaller
   encoder footprint and lower latency alone do not pass that gate. No production
   triage, configuration, packaging, schema, frontend or API change is included.
