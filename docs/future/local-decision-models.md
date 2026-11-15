# Local System One decision models for Hermione

Researched: 2026-11-14. Status: research and proposed evaluation scope.
No models were installed, run, or benchmarked. No application code was changed.
The native monolith is deferred. Decision-model work targets the current Python
server and existing API/worker/triage seams; see the active
[server evaluation plan](../plans/server-decision-models.md). The
[native desktop analysis](native-local-desktop-scope.md) is retained as future
research, including the embedded-runtime options discussed below.

## Recommendation for the existing server

Add a small, replaceable decision layer to the application core. Evaluate
**Strands Decider 2B**, **Laya**, and **GLiNER2.5-Decide** on Hermione's decisions
before choosing the default. Keep the existing local generative model as a
baseline and an escalation path. A specialized decision model should earn its
extra memory, packaging, and maintenance cost.

- **Strands 2B:** first reference candidate for general typed decisions, with a
  documented local inference path. Evaluate directly against the Python app;
  a Python-free native integration is outside the current scope.
- **Laya:** smaller-encoder candidate for server classification. Compare its
  actual task quality and resource use against Strands. Community Core ML exports
  remain future deployment research, not a prerequisite to this integration.
- **GLiNER2.5-Decide:** compare for classification-heavy work such as stream labels
  and routing. Its interface and score semantics require their own adapter.
- **Jev:** optional hosted comparator if explicitly configured later. Public
  documentation reviewed here exposes an API; no public downloadable weights or
  supported embedded runtime were found. Do not make it a local product dependency.

These are candidate rankings for this application, not measured accuracy rankings.
There is no reason to adopt the Strands Agents SDK or replace the whole agent
framework merely to use Strands Decider.

## What these models do

The useful abstraction is **state + question + bounded answer space → decision
and scores/probabilities**. It supports selecting an option, judging a yes/no
proposition, or rating against an ordered rubric. The application combines
individual judgments into policy. Jev documents these as Choice, Noul, and Score.
[TypeSafe introduction](https://docs.typesafe.ai/introduction)

Giving up free text avoids generative formatting failures. It does not eliminate
wrong judgments, missing context, ambiguous labels, distribution shifts, or
prompt manipulation. A constrained output can still select the wrong option.
The probabilistic interface is useful only if its numbers are evaluated for the
task and converted representation actually shipped.

## Options

| Candidate | Local / embedded route | Strength | Main limitation | Role in evaluation |
|---|---|---|---|---|
| **Strands Decider 2B, Qwen3.5 v1** | Python runtime on CPU/MPS or MLX; package a helper, or implement a faithful native runtime | Open checkpoint and training recipe; runtime-defined options; typed choice/yes-no/score | Larger than encoder candidates; native embedding is not a stock chat-model load | General decision reference |
| **Laya family** | Python reference; community Core ML, MLX, and ONNX ports | 421M English / 322M multilingual checkpoints; lower theoretical weight footprint; typed questions | Short default context and task-dependent generalization; ports need fidelity checks | macOS footprint candidate |
| **GLiNER2.5-Decide** | Local Python reference; native export/integration to validate | 340M English model; dynamic labels, multiple classification heads, multi-label output | Not identical to Jev's API or calibration contract | Stream classification/routing challenger |
| **Perplexity Decider Flash v1.3** | Published Qwen3.5-4B decision checkpoint and custom runtime | Typed decisions plus image and span-location capabilities | More weight memory and custom inference; Mac-native deployment not established by this review | Reserve if smaller models fail useful tasks |
| **Existing local LLM with constrained output** | Reuse the native generation runtime already needed for Ask/Chat | Avoid another resident model and use established task prompts | Generative work, scheduling contention, and no automatic guarantee of calibrated scores | Required baseline and escalation path |
| **Fine-tuned small classifier** | Fixed labels on an encoder, then Core ML/ONNX/native runtime | Could be cheaper for stable, frequently used decisions | Needs representative labeled data; less flexible when tasks/options change | Later optimization after actual usage |
| **Jev** | Hosted TypeSafe API in the public materials reviewed | Closely matches the typed probabilistic contract; useful comparison | Requires remote processing; no public embedded distribution identified | Optional, never required for offline use |

Primary sources: [Strands checkpoint](https://huggingface.co/StrandsAgents/strands-decider-2B-qwen3.5-v1-2610),
[Laya model card](https://huggingface.co/convaiinnovations/laya),
[GLiNER2.5-Decide model card](https://huggingface.co/fastino/GLiNER2.5-Decide),
[Perplexity Flash model card](https://huggingface.co/perplexity-ai/pplx-decider-flash-v1.3),
and [Jev model/API documentation](https://docs.typesafe.ai/models).
The named Strands, Laya, GLiNER, and Perplexity cards identify Apache-2.0
licenses; audit the exact weights, base models, ports, and notices selected for
redistribution rather than treating a family name as a license approval.

## What “runs on a Mac” does and does not establish

### Strands

The published v1 Qwen checkpoint is an adapter plus a decision readout, rather
than a normal text-generation checkpoint. Its pointer head reads option-related
hidden states. A generic GGUF conversion or a model name accepted by a chat
runtime does not establish support for that head.
[Strands architecture](https://github.com/strands-labs/strands-decider/blob/main/docs/architecture.md)

The documented MLX engine runs the backbone on Metal but retains Python/Torch
code for the decision head and other inference behavior. Its maintainers report
v19 timings on an M4 Pro of 113 ms at 222 input tokens, 486 ms at 1,118, and
1,764 ms at 4,094. These are their measurements on that checkpoint and machine,
not Hermione benchmarks or v1 performance guarantees. The MLX path also has
quantized-base restrictions, so assume neither ordinary 4-bit loading nor a tiny
download. [Strands inference](https://github.com/strands-labs/strands-decider/blob/main/docs/inference.md)

A bundled app-owned helper can meet the no-user-setup requirement without a
standalone service installation. A Swift/MLX or Rust implementation needs the
tokenizer, prompt construction, adapter handling, option indexing, head, and
temperature behavior checked against the reference. This is an integration
workstream, not merely adding model weights.

### Laya and native exports

Laya's published English model has a 512-token default budget; multilingual has
1,024 by default with a documented longer-context option. State, question, and
options all consume budget. The authors report a large gap between their general
English and task-fine-tuned checkpoints on typed-decisions, so a checkpoint name
containing “decision” is insufficient evidence for unfamiliar workflows.
[Laya model card](https://huggingface.co/convaiinnovations/laya)

[Laya-CoreML](https://github.com/mizorewww/laya-coreml) supplies model programs
usable on CPU/GPU or Neural Engine, with a Python reference wrapper. Its reported
roughly 5 ms Neural Engine result uses a 91-token question padded to 96 on an
M3 Max; loading/warm-up are excluded. The fast ANE bundle has only 96 total tokens,
so it is not a whole-email/document latency claim. General bundles have longer
budgets. A compiled model is useful input to a native app, but tokenization,
preparation, output handling, and calibration still need a Swift/native wrapper.

[Laya-Apple](https://github.com/tc3oliver/laya-apple) is another community runtime
with MLX/ANE routing and explicit parity checks. It reports cases where a naive
Core ML ANE export ran successfully while producing materially different answers.
Its tested hardware/platform coverage is limited. It is an evaluation resource,
not proof that every Mac can run every exported artifact faithfully.

For Tauri or Electron, an [ONNX Laya export](https://github.com/receptron/laya/blob/main/onnx/README.md)
is a useful alternative to investigate. It publishes raw uncalibrated logits, so
the host must apply the saved temperature and valid-option normalization.
Do not double-calibrate or treat raw logits as probabilities.

### Other checkpoints

GLiNER2.5-Decide is explicitly designed for operational classification and
multi-label decisions. Validate its reported scores and the needed native export;
do not assume its classification output matches a Jev Noul probability.
[GLiNER model card](https://huggingface.co/fastino/GLiNER2.5-Decide)

Perplexity Flash v1.3 includes a custom decision head and attention behavior.
Its card warns that ordinary causal inference does not reproduce the checkpoint.
Its richer capabilities warrant a look if needed, but do not make it an easy
drop-in for Hermione's existing generative runtime.
[Perplexity model card](https://huggingface.co/perplexity-ai/pplx-decider-flash-v1.3)

For scale, 421M parameters at two bytes each is about 0.84 GB of weights; 1.9B is
about 3.8 GB. These are arithmetic lower bounds for that representation, not
installed package sizes or measured resident memory. Activations, tokenizer,
runtime, adapters, caches, and a concurrently loaded generation model add cost.

## The first Hermione decisions

The current email path in `src/hermione/ingest/streams/triage.py` already runs
sender deny/allow rules and bulk-header checks before an LLM. `_classify` then
asks for four floating-point values in JSON: promotional, urgent, needs_reply,
and informational. Failures return all-zero scores. Policy and labels use fixed
thresholds.

This is the best initial replacement point. Ask four independent yes/no
questions. An email may be both informational and need a reply, so a single
four-way mutually exclusive choice would change the semantics. Preserve
deterministic rules first, and distinguish **unavailable/unknown** from four
negative answers. Existing generated scores and thresholds are not a calibrated
reference to preserve.

| Proposed use | State and question | Action boundary |
|---|---|---|
| Email/feed triage | Clean subject, sender, useful excerpt, source context; is it promotional, time-sensitive, or actionable? | Reversible labels or quarantine; user capture preferences override the model |
| Query routing | Query plus available tools; lexical search, semantic retrieval, graph lookup, or cited answer? | Select among permitted operations; uncertain cases use the normal retrieval path |
| Retrieval relevance | Query plus candidate chunk; does this contain relevant evidence? | Rerank a bounded candidate set, not scan the corpus with the decision model |
| Evidence checks | Individual claim plus cited passages; supported, contradicted, or insufficient? | A quality signal for generation; no proof that a factual claim is true |
| Entity/relationship suggestions | Candidate pair and supporting passages; same entity, related, or unrelated? | Suggest first; no irreversible merge based solely on model confidence |
| Enrichment scheduling | Content features and available derivations; is expensive enrichment useful? | Delay or prioritize optional work; do not discard original content |

Personal importance is a different target from urgency or spam. With zero users
and no corpus, the app has no reliable personal training signal. Start with
explicit preferences and measurable generic tasks, then collect local corrections
if the user wants personalization. Fine-tuning is not a prerequisite to the first
evaluation.

## Application contract

The core should own a decision interface independent of HTTP or the UI framework.
Each result records decision/task ID, model and weight revision, question/rubric
version, valid choices, scores with explicit semantics, truncation/coverage,
runtime representation, and the resulting policy action. Store user corrections
separately from model output.

Policy decides whether to act, defer, or ask for review. Keep permissions,
destructive-action requirements, and user-selected capture rules deterministic.
No content-bearing requests go to a hosted comparator unless explicitly enabled.

Cache only against the full relevant state and task/model/rubric version.
Bound batch size and queues; share scheduling with embeddings and generation.
On resource exhaustion or unsupported input, return an explicit unavailable or
abstained result. Do not silently substitute another model under the same
confidence threshold.

For long documents, retrieve relevant passages or evaluate bounded windows and
preserve their provenance. Combining window probabilities needs evaluation;
max or mean does not automatically yield a document-level probability. Record
truncation and never imply the model inspected omitted content.

## Evaluation before integration

Start with email triage, query routing, and passage relevance. Use existing test
fixtures plus manually reviewed representative examples, including ambiguous and
negative cases. Aim for 100–200 reviewed examples per decision for initial
screening, with more data before setting aggressive automation thresholds. Keep
calibration and final test sets separate; synthetic examples alone cannot prove
real-world quality.

Compare the three shortlisted models with the existing local LLM and deterministic
baselines. Evaluate:

- Precision/recall per decision, confusion matrices, and failure severity; favor
  avoiding important-email quarantine over maximizing aggregate accuracy.
- Probability calibration using proper scoring metrics such as Brier/log loss,
  reliability plots, and accuracy versus abstention/coverage. Do not translate a
  framework's “confidence” field directly into a correctness percentage.
- Wording and option-order sensitivity, large choice sets, multilingual input,
  prompt instructions embedded in content, missing evidence, and long inputs.
- Warm and cold p50/p95 latency, peak memory, model-load/download footprint,
  energy, and contention while local chat or document processing is active.
- Reference-versus-export probability fidelity, selected options, and policy
  actions after conversion/quantization, on every supported hardware class.

The model with the best benchmark average need not be the best shipped default.
Choose the smallest candidate that clears Hermione's task-quality and runtime
gates. A smaller resident model plus abstention/escalation may serve the desktop
better than a larger always-loaded model, but that is a hypothesis to measure.

No framework rewrite is required. The existing Python service/worker can load a
selected checkpoint, or use a private shared inference process if measured
concurrency and model reuse justify it. Clients continue to call Hermione's API.
The embedded Swift/Tauri/Electron routes above are deferred research.
