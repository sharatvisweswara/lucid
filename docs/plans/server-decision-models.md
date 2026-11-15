# Server decision model evaluation and integration

## Outcome and scope

Reduce generative-model work and make narrow decisions measurable within the
existing Python client/server architecture. Start with email triage, then
consider query routing and candidate relevance after the first task is useful.
Keep FastAPI thin, Procrastinate durable, Postgres authoritative, and Agno for
the existing chat loop. No native model conversion or agent-framework migration
is required.

Priority: P1, next after the deployment baseline. Evaluation fixtures and task
definition can be prepared earlier, but production enablement depends on a
working deployment/configuration path and a green browser baseline.

## Approved shadow ensemble (2026-11-15)

The user approved a shadow experiment and support for multiple interchangeable
deciders with majority voting. This reopens the backend interface and bounded
shadow integration independently of production model selection. S1's no-go is
still a gate on automatic admission/quarantine replacement, not on collecting
shadow evidence. There are zero users and no legacy data to migrate.

Implementation verified in `1c23584` (core), `5e823dd` (offline bridge), and
`fd29cc2` (email integration); diagnostics are in `7ef9bea`. The experiment is
opt-in and remains disabled in existing operator configuration. See
[the operator guide](../guides/decision-shadow.md).

Implemented scope:

- Add a reusable four-independent-label decision contract and equal-weight
  ensemble. A single decider passes through. Strict majority is over valid
  yes/no votes per label; exact score 0.5 abstains. Even splits remain ties;
  zero valid votes remain unknown. Record yes/no/abstain/failure counts and
  configured/participating decider identities. Degraded participation must be
  visible, including a lone survivor of a larger ensemble. Vote fractions are
  agreement, never calibrated confidence. Reject duplicate decider identities.
- Keep the existing classifier, sender/bulk precedence, scores, labels and
  dispositions authoritative. Optional shadow evaluation runs only on the
  existing classifier path. Persist a separate versioned JSON shadow report in
  the triage ledger and expose it for inspection without replacing old scores.
  Disabled mode performs no additional inference. No rule-short-circuit calls.
- Support explicit local Ollama deciders and fixed-argv offline command
  deciders, without cloud fallback, model pulls or new mandatory dependencies.
  A standalone bridge reuses the pinned S1 runtimes for Laya, Strands and GLiNER.
  Initially command inference uses an isolated process per invocation, one
  model at a time: cold loading is included in latency and is an explicit
  experimental cost, not a warm inference claim or supported release topology.
- Bound excerpt size, output size, concurrency, per-decider and overall elapsed
  time; terminate/reap command children on timeout/cancellation. Unsupported
  language, incomplete evidence, malformed output and unavailable models must
  produce explicit non-votes. Never persist source body, raw model output,
  command arguments or secrets in the shadow report or exception messages.
- Add opt-in operator configuration and a guide with one-decider and ensemble
  examples, tie/failure semantics and how to inspect disagreement. No automatic
  activation on this Mac or changes to existing operator configuration.

Shared implementation seam: `hermione.decisions.service.evaluate_shadow` is an
async keyword-only function accepting `subject`, `sender`, `body`, `deciders`
(list of JSON configurations), `timeout_seconds`, `language` (default `und`),
and `body_truncated` (default false), returning a JSON-serializable report.
`validate_deciders(configs)` validates the configuration without inference and
raises a sanitized ValueError. Decider configs use unique `id`, `kind` (`ollama`
or `command`), explicit `model`/`revision` provenance, and either local
`base_url` or a fixed `command` argv array. Command stdin is one JSON object
containing `subject`, `sender`, `body`, `language` and `body_truncated`; stdout
is one JSON object containing `status` (`ok`, `unknown`, `unavailable`, `error`),
four `scores` on success, and `semantics`/`revision` provenance. No source/raw
output is echoed. A protocol violation is a failed non-vote.

Acceptance: deterministic tests cover single/odd/even/no-decider voting,
per-label ties/abstentions, partial/all failure, duplicate identities, malformed
or nonfinite scores, timeouts/cancellation, disabled mode, deterministic rule
precedence, durable ledger serialization and unchanged admission semantics.
Run a bounded real local model smoke independently of deterministic stubs and
record its exact scope. Update roadmap and operator guide after verification.

Verification: 75 core tests, 28 integration tests, 14 standalone bridge tests and
23 diagnostics tests passed. Fresh/repeated migration and downgrade/re-upgrade
checks passed on an isolated database. A real synthetic two-decider request
completed through the backend, pinned offline Laya bridge and installed Ollama
in 6.07 seconds; both returned valid scores. This verifies the assembled
protocol, not accuracy, independent error diversity or resource contention.
The source report and limits are in
[the local evidence](../history/decision-shadow-local-smoke-2026-11-15.md) and
[the integrated ensemble report](../history/decision-shadow-ensemble-2026-11-15.json).
Shadow collection applies only to the ordinary classifier path in explicit
all-mail streams; selective capture and rule short circuits collect no shadow
reports. A dedicated session advisory-lock connection now uses autocommit so
model calls do not retain an idle transaction; exclusion and cancellation
release tests passed. Optional encoder runtime release packaging, personal
content observations, human-reviewed labels and promotion remain open.

Reference: [local decision model research](../future/local-decision-models.md).
Its model/runtime observations are dated 2026-11-14; verify current versions,
licenses, and supported hardware during evaluation rather than pinning this
plan to mutable upstream defaults.

## First task and contract

`src/hermione/ingest/streams/triage.py` currently asks a chat model for four
floating-point scores in JSON, then maps scores into labels/admission policy.
The shadow slice observes an independent ensemble alongside that classifier.
Any future automatic replacement must preserve deterministic sender deny/allow,
bulk-header rules, selective capture preferences, and the review ledger.

Ask four independent yes/no questions: promotional, urgent, needs reply, and
informational. A message can satisfy several. Do not turn them into a single
mutually exclusive four-way choice. Model unavailability/abstention must be
distinct from four negative answers; do not inherit the existing all-zero
failure fallback as though it represented measured confidence.

Application policy owns thresholds and disposition. Model outputs cannot
override user capture preferences, make destructive changes, or provide their
own authorization. Uncertain cases go through the existing review/quarantine
flow or an explicitly configured local-model fallback. Persist which path ran.
No silent cloud fallback or cloud submission of corpus content.

## Task sequence

### S1 Define and evaluate the decisions

**Bounded screening complete; S1 acceptance remains open.** Commit `2a3b3ef`
adds a standalone pinned harness, raw evidence and 128 provisional synthetic
messages in 64 disjoint scenario families (48 calibration, 80 test). All final
model/baseline runs completed without inference errors; 21 harness tests passed.
The result is **NO-GO for production selection or automatic S3 integration**. Weak label
quality and non-transferring quarantine bounds do not establish a useful matched
risk tradeoff. Keep the current classifier. Human-reviewed representative labels,
a fresh untouched test set and concurrent ingest/chat resource measurements
remain required. The user selected the current M4 Mac as the deployment target
on 2026-11-15; prior local screening still does not establish contention or
matched-risk acceptance on that server. CPU Torch candidates and the
resident Metal Ollama baseline are distinct runtime observations, not a universal
speed ranking. See [the evaluation guide](../guides/decision-model-evaluation.md)
for exact artifacts, metrics, limitations and remaining gates.

- Create a reviewed fixture set covering ordinary and ambiguous email,
  newsletters, automated notifications, actionable messages, missing content,
  quoted instructions, and relevant languages. Include messages with multiple
  positive labels. Use existing fixtures and reviewed synthetic/public inputs
  initially; zero users means no personal training corpus exists.
- Start with 100–200 examples per decision for screening. Hold out test cases
  and separate probability calibration from final evaluation. Require more
  representative observations before aggressive automatic admission thresholds.
- Compare Strands Decider 2B, Laya, and GLiNER2.5-Decide with the current local
  generative classifier and deterministic baselines. Verify the exact checkpoint
  and package versions, answer semantics, licenses, and weight downloads.
- Measure precision/recall by label, false quarantine of useful messages,
  abstention/coverage, Brier/log loss and calibration, cold/warm p50/p95 latency,
  memory, and concurrent ingest/chat impact on the actual server hardware.
  An aggregate leaderboard score or reported confidence is not an acceptance
  threshold for Hermione.
- Acceptance: produce a reproducible comparison and an explicit go/no-go
  decision. At a matched false-quarantine rate, a candidate must improve useful
  label quality, warm latency, or memory without violating deterministic rules
  or the supported server's resource budget. Define the measured operating
  point in the result, select the smallest qualifying model, and retain the
  current classifier if no candidate improves that tradeoff.

### S2 Add a backend decision interface

The approved shadow ensemble above can implement this interface before S1
selects a useful candidate. Automatic production use still depends on S1.
The shadow interface and bounded local adapters are implemented; the remaining
items below describe promotion and supported serving requirements.

- Put inference adapters behind a service interface shared by ingest and
  workers. Specify typed input/questions and structured output with explicit
  probability/score semantics, unknown/unavailable status, and input coverage.
- Record task/rubric version, model/checkpoint revision, runtime representation,
  truncation, policy version, and fallback/abstention path. Existing `scores`
  and `classifier_version` fields may satisfy part of this; add only the state
  actually needed for evaluation and review.
- Choose in-worker loading for a bounded initial topology or a private shared
  inference process when measured model reuse/concurrency justifies it. Avoid
  loading a large checkpoint per request or once per uncontrolled worker.
- Bound concurrency, request length, timeouts, and queue impact. Schedule
  decision inference so it cannot starve capture, embeddings, or interactive
  chat. Explicit configuration disables/enables the feature.
- Acceptance: contract tests cover the selected adapter's output shapes,
  valid-option masking, cancellation/timeouts, missing weights, unavailable
  runtime, and malformed results. No database transaction spans model execution.

### S3 Integrate triage behind a controlled switch

The shadow-only switch, separate ledger report and additive detail API field
are implemented. The following automatic-policy work remains gated on S1;
ensemble agreement alone does not satisfy that gate.

- Preserve deterministic rule order and existing source admission semantics.
  Apply calibrated per-task policy to model judgments; keep review and retry
  behavior explicit. A provider error must not masquerade as a negative result.
- Expose the actual classifier/model version and score meaning in the existing
  triage explanation. Do not display a normalized confidence field as a
  percentage likelihood of correctness.
- Verify missing/truncated email evidence rather than assuming every message
  fits the selected model's context window. Classify a bounded useful excerpt
  and record its coverage; do not imply the entire message was inspected.
- Acceptance: deterministic API/worker/UI tests prove rule precedence, four
  independent labels, uncertainty handling, source preferences, ledger metadata,
  disabled-feature behavior, and review/admit/reject/undo. Run a real local
  checkpoint smoke separately from deterministic model stubs.

### S4 Package and operate the selected model

Depends on D1–D3 in [server deployment](server-deployment.md).

- Define a pinned model artifact/cache path, explicit download/provisioning,
  memory/disk expectations, offline-after-provisioning behavior, and private
  endpoint configuration if inference is separated from workers.
- Keep the feature optional for baseline startup. Diagnostics distinguish
  disabled, downloading, ready, unavailable, and overloaded states without
  exposing source content or credentials.
- Acceptance: released deployment artifacts can enable the model on supported
  hardware without manual Python package surgery. Restart reuses weights;
  removal, missing-model recovery, and memory exhaustion have explicit outcomes.

### S5 Extend only after triage earns its cost

Priority: P2; not part of the first integration.

Query routing can choose among existing permitted retrieval/answer operations.
Relevance judgments can rerank a bounded retrieved candidate set. Each new
decision requires its own task data, calibration, latency budget, and acceptance
criteria. Evidence checking and entity-match suggestions remain research until
they demonstrate useful quality; no automatic entity merges or claimed factual
verification based on confidence alone.

## Risks and completion

Context truncation, option wording/order sensitivity, domain/language drift,
misleading confidence, and model contention are the primary risks. Evaluate the
exact deployed representation: quantization or a different runtime can change
both options and probabilities. Keep an audited local fallback and make model
changes invalidate the relevant evaluation/calibration assumptions.

Do not fine-tune on assumed user preferences when there is no personal corpus.
Do not add a mandatory external hosted model, a new graph engine, or a native
conversion project. Jev may be an explicit opt-in comparator later, but hosted
access is unnecessary to execute this plan.

The first outcome is complete when S1–S4 pass, deployment diagnostics and guides
describe the selected model, and the existing triage/retrieval workflows remain
green. Archive the completed integration plan only after recording the measured
quality/runtime results and outstanding follow-on decisions.
