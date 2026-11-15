# Email shadow decisions

Shadow decisions are an opt-in experiment. The existing classifier, its scores,
labels, classifier version, policy thresholds and admission decisions remain
authoritative. A separate versioned JSON report records the experiment. This
integration does not establish model quality or authorize production replacement;
the [evaluation gates](decision-model-evaluation.md) remain open.

## Scope and activation

The default is `DECISION_SHADOW_ENABLED=false`, with no configured deciders.
Disabled mode adds no inference. Shadow runs only after the ordinary classifier
in email streams explicitly configured with `email_capture.strategy=all`.
Deny-sender/domain, allow-sender/domain, bulk-header and no-classifier paths do
not call it. Selective Starred / Flagged capture does **not** collect shadow
reports, including for admitted captures. Shadow never fetches skipped bodies.

Apply migrations (`task migrate`) before starting the updated backend. To opt in,
edit your private backend env file, configure at least one decider, set the
enable flag, and restart the worker. Restart API/migrate services with that same
configuration as appropriate for your deployment. Do not put these settings in
browser build variables. Enabling with an empty array fails configuration
validation; invalid configs are rejected without inference. No weights are
downloaded and no hosted fallback is selected by shadow evaluation.

For one already-installed local Ollama model:

```dotenv
DECISION_SHADOW_ENABLED=true
DECISION_SHADOW_DECIDERS=[{"id":"local-chat","kind":"ollama","model":"llama3.2:3b","revision":"REPLACE_WITH_INSTALLED_DIGEST","base_url":"http://127.0.0.1:11434"}]
DECISION_SHADOW_TIMEOUT_SECONDS=60
DECISION_SHADOW_LANGUAGE=und
```

Use the native Ollama URL, without `/v1`. Obtain the installed model's digest
from `curl -s http://127.0.0.1:11434/api/tags`; replace the revision placeholder
with that exact digest. The adapter checks installed provenance before inference.
It never pulls a missing model. In Compose use `http://host.docker.internal:11434`
when appropriate; the allowed endpoints are local loopback or that host alias.
This example does not assert that a model is installed on your server.

`DECISION_SHADOW_LANGUAGE=und` explicitly means unspecified. Ollama can evaluate
that scope; the English-only encoder bridge requires the operator to explicitly
assert `en` for known English input. This is an operator assertion, not language
detection. Unsupported or unasserted language becomes a non-vote where required.

For multiple deciders, `DECISION_SHADOW_DECIDERS` is a JSON array. For example,
combine the Ollama entry above with the following command entry in the same array:

```json
{
  "id": "laya-pinned",
  "kind": "command",
  "model": "convaiinnovations/laya",
  "revision": "85cc74ddae6109077ebe2853a9b3077fb6606a78",
  "command": [
    "/absolute/path/hermione/scripts/decision_eval/.venv/bin/python",
    "/absolute/path/hermione/scripts/decision_eval/shadow_bridge.py",
    "--adapter", "laya",
    "--cache", "/absolute/path/hermione/scripts/decision_eval/.cache/hub"
  ]
}
```

Use absolute paths reachable by the worker. Provision the pinned Python 3.12
runtime and cached snapshots separately using the
[evaluation guide](decision-model-evaluation.md#reproduce-without-changing-application-dependencies).
`uv sync --frozen --directory scripts/decision_eval --python 3.12` prepares that
optional runtime; provisioning weights is a separate explicit operation.
The bridge supports `laya`, `strands` and `gliner`; its pinned checkpoint revision
must exactly match the configured revision. Consult `PINS` in
`scripts/decision_eval/shadow_bridge.py` for the other entries. Optional encoder
packages are outside the application's mandatory dependencies. Packaging this
runtime into supported release artifacts remains open; a checkout command path
is not a supported container deployment topology.

Give each decider a unique `id`. Duplicate underlying endpoints/models or command
identities are rejected even if assigned different IDs. At most 16 deciders are
accepted. A fixed argument array is executed directly, without shell expansion;
do not put credentials in arguments. Use trusted local commands only. The command
protocol receives subject, sender, bounded body, language and coverage on stdin;
it must return only the structured decision response on stdout.

To turn off, set `DECISION_SHADOW_ENABLED=false` and restart the worker. Previously
stored reports remain available. Settings do not change your stream capture
strategy or enable the ordinary classifier.

## Reading votes

Each model answers four independent labels: promotional, urgent, needs_reply and
informational. Scores above 0.5 vote yes; below 0.5 vote no; **exactly 0.5 abstains**.
A label uses equal-weight strict majority among its valid yes/no votes. A single
valid decider passes through; an even yes/no split remains `tie` with null value.
No valid votes means `unknown`, not four negative answers. A failure, timeout,
malformed response, unsupported language, missing model or incomplete evidence
is a non-vote, never a negative vote.

Reports retain each label's yes/no/abstain/failure counts, configured and
participating identities, model/revision provenance, score semantics, duration
and coverage. A lone survivor in a larger configured ensemble is explicitly
degraded even when its agreement fraction is 1.0. Agreement measures agreement
among valid votes; it is not confidence or a calibrated probability of being
correct. Correlated deciders are not independent evidence. More deciders do not
resolve a poor rubric or unreliable scores.

## Bounds and operating cost

The shadow excerpt is bounded to 2,000 body characters, 512 subject characters
and 320 sender characters. Inline plain-text body parts are combined; attachments
are excluded. Body clipping includes an explicit truncation marker. Oversized
headers, undecodable text and HTML-only messages also mark evidence incomplete.
An incomplete prefix is never presented as a complete email: core evaluation
returns non-votes before model execution. This deliberately limits experiment
coverage rather than silently voting on omitted material.

Deciders run sequentially, one model at a time. Commands start an isolated process
for every message; imports, checkpoint cold loading and inference all count
against the elapsed budget. There is no warm model-serving claim. The default
overall budget is 60 seconds, configurable above zero up to 120 seconds, with a
30-second per-decider cap. The core reserves a small cleanup budget, bounds
stdout/stderr and kills/reaps owned command children on timeout or cancellation.
A process-wide busy slot skips overlapping shadow calls rather than queuing
them. It does not coordinate separate worker processes; operators must bound
worker parallelism for their resources.

All-mail polls wait for this bounded extra work. Throughput and concurrent
ingest/chat resource use have not been established by these integration tests.
Model evaluation runs outside database transactions, including the dedicated
session-level advisory-lock connection. Ordinary errors produce a sanitized
unknown report and retain the baseline result; cancellation propagates. Shadow
availability never gates backend readiness or introduces an admission mode.
Diagnostics report configuration only; ledger reports show actual outcomes.

## Inspecting a report

Reports are stored in the nullable `stream_triage_ledger.shadow_decision` JSONB
column. Existing `scores` and `message_ref` retain their original meaning. To find
recent report IDs using your private database connection:

```sql
SELECT id, disposition, decided_by_rule, scores, shadow_decision
FROM stream_triage_ledger
WHERE shadow_decision IS NOT NULL
ORDER BY decided_at DESC
LIMIT 20;
```

Then inspect `GET /api/quarantine/{ledger_id}`. Despite the historical route name,
the detail endpoint accepts any existing ledger row, including indexed items:

```sh
curl -s http://127.0.0.1:8000/api/quarantine/123
```

Its additive `shadow_decision` field carries the report; the list response may
leave that field null. Service callers can also use `get_ledger_entries` and its
dataclass serialization. No web UI or new CLI mode is required. Compare baseline
`scores`/`decided_by_rule` with shadow label outcomes, taking unknown, ties,
coverage and degraded participation into account.

Unrelated ledger upserts omit the field and preserve the last report. An explicit
report replaces it; explicit null clears it. A deliberately rerun email triage
writes its current report, or null if disabled or rule-short-circuited, so stale
evidence is not attached to a new decision. Normal polling deduplicates existing
ledger entries and does not rerun them automatically.

Reports exclude source bodies, raw model output, command arguments and secrets.
Their provenance and coverage are for audit, not evidence that quality was
validated. Deterministic integration tests use synthetic messages and stubs;
this guide makes no claim of an experiment on personal content.
