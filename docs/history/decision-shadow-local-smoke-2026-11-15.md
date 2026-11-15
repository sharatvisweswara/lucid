# Offline shadow bridge local smoke — 2026-11-15

The optional command bridge returned `ok` for one synthetic Laya request on the
local Apple M4 Pro. This verifies the standalone process protocol and one real
checkpoint execution. It establishes no accuracy, human-label, production
selection, warm-serving, contention, throughput, or deployment acceptance result.
The existing S1 no-go and remaining acceptance gates still apply.

## Implementation and contract

`scripts/decision_eval/shadow_bridge.py` imports no Hermione application module,
opens no database, and uses the existing pinned evaluation runtime and adapters.
It accepts exactly `--adapter laya|strands|gliner --cache <absolute-path>` and
reads one UTF-8 JSON object from stdin through EOF. The parent must close stdin,
bound concurrency and elapsed time, and terminate/reap the process on timeout or
cancellation. Each invocation imports and loads only its selected candidate.

The request must contain exactly `subject`, `sender`, `body`, `language`, and
`body_truncated`. The first four fields are strings; truncation is a JSON boolean.
The wire limit is 65,536 bytes. Subject/sender/body limits are 512/320/2,000 Unicode
characters, respectively. Excess evidence, blank body, or `body_truncated: true`
causes an explicit non-vote; the bridge never silently excerpts a request. This
experiment supports only explicit `language: "en"` for every candidate, including
Strands; `und`, language variants, and other languages abstain before runtime or
model loading. Existing adapter context checks can further abstain.

Stdout contains exactly one small JSON object with `status`, `semantics`, and
`revision`. Only `status: "ok"` includes all four finite scores in `[0,1]`.
Non-votes include a static `code`, with no scores, exception text, source fields,
raw native output, command arguments, paths, or credentials. Statuses are `ok`,
`unknown`, `unavailable`, or `error`. Normal protocol responses exit zero;
unexpected process failure remains a failed non-vote for the command caller.
For a valid adapter selection, malformed requests and unavailable runtimes retain
that candidate's pinned revision and native S1 semantics. Invalid argv has
`unavailable` provenance because no valid adapter selection was established.

The finite diagnostic codes are `invalid_arguments`, `request_too_large`,
`invalid_request`, `incomplete_evidence`, `evidence_too_large`,
`unsupported_language`, `python_runtime_mismatch`, `runtime_version_mismatch`,
`runtime_missing`, `checkpoint_pin_mismatch`, `checkpoint_incomplete`,
`checkpoint_missing`, `checkpoint_metadata_invalid`, `model_load_failed`,
`native_context_incomplete`, `inference_failed`, `invalid_prediction`, and
`bridge_failed`. Native and Python stdout/stderr are suppressed for the whole
one-shot process, including library shutdown, so diagnostics cannot leak source
text or corrupt the protocol. Native library warnings are deliberately discarded.

CPU execution uses two Torch intra-op threads and one inter-op thread, plus
two-thread OMP/MKL/OpenBLAS settings. Laya uses the S1 calibration-selected
`choice` representation with `A=yes`, `B=no`, in original option order; Strands
uses `noul`, and GLiNER retains its binary softmax schema. No extra fitted S1
screening temperatures are applied. Scores retain the native S1 semantics and
are unvalidated for email; ensemble agreement is not calibrated confidence.

The bridge requires Python 3.12 and the exact versions in the existing eval
environment. It validates fixed checkpoint revisions against the committed S1
manifest and requires all selected runtime files with their recorded sizes.
Strands also requires its pinned Qwen base snapshot and verifies the base
revision used by its pinned loader. File size checks detect missing/partial
artifacts; they do not replace provisioning hashes or audit arbitrary local
operator modifications. HF/Transformers offline flags and the explicit cache are
set before model imports; Python socket connection methods are blocked even for
loopback. There are no downloads, model pulls, new packages, cloud fallback,
application configuration changes, or Ollama/system configuration changes.

## Retained artifacts and runtime

Discovery was limited to the current checkout, its committed S1 evidence, and
`git worktree list`; no whole-disk search was used. The current checkout has no
eval `.venv` or `.cache`. The retained S1 workspace contains both:

```text
/Users/sharat/orca/workspaces/hermione/hermione-s1-decision-evaluation/scripts/decision_eval/.venv/bin/python
/Users/sharat/orca/workspaces/hermione/hermione-s1-decision-evaluation/scripts/decision_eval/.cache/hub
```

The retained interpreter is Python 3.12.10, Clang 20.1.0, on
`macOS-26.5.1-arm64-arm-64bit`. The machine reports Apple M4 Pro and
25,769,803,776 bytes of physical memory. Runtime metadata matched all pins:

| Package | Version |
| --- | --- |
| torch | 2.15.0 |
| transformers | 5.23.0 |
| peft | 0.21.3 |
| huggingface-hub | 2.4.0 |
| strands-decider | 0.3.0 |
| laya | 0.4.32 |
| gliner2 | 2.1.0 |
| psutil | 7.2.2 |

All three candidates' selected artifacts passed the bridge's preflight size/pin
checks, including the Strands base model. Their pinned revisions are:

| Candidate | Checkpoint | Revision |
| --- | --- | --- |
| Laya | convaiinnovations/laya | `85cc74ddae6109077ebe2853a9b3077fb6606a78` |
| Strands | StrandsAgents/strands-decider-2B-qwen3.5-v1-2610 | `216d1ccb46a9e9b036eb9187b248db98480f77d4` |
| Strands base | Qwen/Qwen3.5-2B-Base | `b1485b2fa6dfa1287294f269f5fb618e03d52d7c` |
| GLiNER | fastino/GLiNER2.5-Decide | `9d1bfb848cd16d93ee56ccbc59cd92bf0f284d90` |

Laya's `model.safetensors` is 842,609,210 bytes; the six required local Laya
runtime files total 846,195,734 logical bytes, excluding documentation, unused
multilingual/task variants, HF cache overhead, and Python packages. Existing
artifacts were reused in place without reprovisioning or modification.

## Single real Laya smoke

Started at `2026-11-15T17:21:03.377432+00:00`. A stdlib subprocess harness launched
the absolute retained interpreter and the current checkout's absolute bridge
path from `/tmp`, with `--adapter laya` and the absolute retained Hub cache.
It sent one 202-byte synthetic request with explicit English and complete body,
closed stdin, captured stdout/stderr, and imposed a 90-second subprocess timeout.
The fixture was an invented completed-batch notification from an
`example.invalid` sender, with no personal data or human accuracy label.

| Observation | Result |
| --- | --- |
| Candidate / representation | Laya / choice A=yes, B=no / CPU eager |
| Process exit / protocol status | 0 / `ok` |
| Scores | Four finite bounded values; deliberately not reported as accuracy evidence |
| Cold process elapsed | 4,342.4577079713345 ms |
| Child peak RSS | 2,220,638,208 bytes |
| Stdout / stderr | 250 bytes, one JSON object / 0 bytes |
| Stdout SHA-256 | `56974608371ef2d6a422fbfd4ddf7aae237de2ba346c99680982122014c68534` |
| Bridge SHA-256 | `27a108cfadc942ad3b41bd226f3966d19e5ce691538d712bd0e1e5702005af40` |
| Returned semantics | `native_temperature_scaled_binary_option_probability_unvalidated_for_email` |

Elapsed time is measured outside the child with `time.perf_counter`, from
process creation through exit. It includes interpreter startup, imports, model
load, artifact checks, the first and only inference, and shutdown; these phases
were not separately timed. The OS filesystem cache was uncontrolled and may
have been warm. This is one cold-process observation, not a warm latency or
tail-latency measurement.

Memory is macOS `resource.getrusage(RUSAGE_CHILDREN).ru_maxrss` in bytes from a
fresh harness that spawned exactly this one child. It covers the child's process
high-water RSS, including imports and model loading; it excludes the harness,
other applications, resident Ollama models, system-wide pressure, and ingest/chat
contention. A narrow process check found no active `evaluate.py` or
`shadow_bridge.py` peer immediately before this launch; this was not a global
workload-idleness guarantee. No Ollama inference or configuration action was run.

Real Strands and GLiNER bridge inference were **not executed**. Their artifact
preflight and weight-free adapter/context tests passed, but these are explicit
unexecuted inference gates rather than claimed model smoke successes. No
three-candidate sequence or concurrency experiment was attempted.

## Deterministic checks

Fourteen stdlib tests passed under the retained Python 3.12.10 interpreter and
the application Python 3.13.11 interpreter. They require no model weights or
third-party model imports. Tests cover strict JSON/schema/duplicate keys and
trailing requests, bounded reads, invalid UTF-8/surrogates and nesting, coverage
and language non-votes before load, runtime/pin failures, missing/partial weights,
Strands base revision, finite four-label scores, safe error handling, candidate
revision/semantics mapping, and execution from an arbitrary cwd. Stubbed adapter
tests retain native Laya/Strands/GLiNER context checks and verify Laya A/B mapping,
CPU/thread configuration, offline flags, and network blocking. Subprocess tests
verify Python/native stdout/stderr and library shutdown noise cannot leak a
source marker or add a second protocol object. Ruff check and format check pass.

```sh
.venv/bin/python -m unittest discover -s scripts/decision_eval -p test_shadow_bridge.py -v
/Users/sharat/orca/workspaces/hermione/hermione-s1-decision-evaluation/scripts/decision_eval/.venv/bin/python -m unittest discover -s scripts/decision_eval -p test_shadow_bridge.py -v
.venv/bin/ruff check scripts/decision_eval/shadow_bridge.py scripts/decision_eval/test_shadow_bridge.py
.venv/bin/ruff format --check scripts/decision_eval/shadow_bridge.py scripts/decision_eval/test_shadow_bridge.py
```

## Coordinator assembly and verification

The backend core (`1c23584`), bridge (`5e823dd`), email integration (`fd29cc2`)
and configuration-only diagnostics (`7ef9bea`) are integrated on main. The
[sanitized ensemble report](decision-shadow-ensemble-2026-11-15.json) preserves
the exact source hashes, checkpoint identities, native score semantics, vote
tallies and elapsed times for one additional synthetic two-decider request.
No input body, sender, subject, command arguments or cache paths are in that
report. The fixture was an invented completed-batch FYI with no action/reply
requested; it was not a human-reviewed quality example.

The application Python 3.13.11 called the actual backend service with explicit
English and a 60-second total budget. It invoked the retained Python 3.12 Laya
bridge first, then the existing HTTP loopback Ollama model `llama3.2:3b` pinned
to digest `a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72`.
Both deciders returned `ok`: 4.74042 seconds for the cold-process command and
1.330896 seconds for the HTTP call, 6.07157 seconds overall. Both voted no for
promotional/urgent/needs_reply and yes for informational. The check asserted
valid tallies and majority/tie/unknown behavior without treating agreement as
accuracy. Model/OS cache residency was uncontrolled; no integrated memory,
contention, throughput or warm-runtime comparison was measured.

Final source verification:

```sh
env -u DATABASE_URL TEST_DATABASE_URL=postgresql+psycopg://hermione:hermione@127.0.0.1:19432/hermione_shadow_combined_test uv run pytest -q
uv run ruff check src tests scripts
uv run python -m unittest discover -s scripts/decision_eval -p test_evaluation.py -q
git diff --name-only a956663 HEAD -- '*.py' | xargs uv run ruff format --check
```

Results: **708 backend tests passed, 2 opt-in tests skipped in 22.14 seconds**;
Ruff passed; the 21 original evaluation regression tests passed; all 19 changed
Python files passed format checks. The backend suite includes 75 new core tests,
28 shadow integration tests and 23 diagnostics tests. The 14 standalone bridge
tests above passed separately. Fresh/repeated migration and new-migration
downgrade/re-upgrade checks passed on `hermione_shadow_integration_test`, reaching
`f6c2a8d1b9e3` with a nullable JSONB column. Only isolated test databases were
used; the shared Postgres service stayed running.

The first combined run found a stale entity-migration test that upgraded to
`head` but asserted the previous revision. Test-only commit `3575318` compares
the actual migration head while retaining real upgrades and entity assertions;
all five migration tests passed. A later invocation unnecessarily exported
`DATABASE_URL`, overriding an env-file fixture; the final command above removes
that override. Neither issue required weakening application assertions or
changing model/admission behavior.

The feature remains disabled in existing operator configuration. This verifies
an opt-in source implementation and a synthetic real service invocation, not
personal-content observations or a published deployment. The first email scope
is the ordinary classifier branch of explicit all-mail streams; selective
capture and deterministic rule short circuits do not collect shadow results.
Optional encoder release packaging, real Strands/GLiNER bridge inference,
human-reviewed labels, fresh held-out quality, and concurrent workload resource
measurements remain open. No automatic policy promotion was made.
