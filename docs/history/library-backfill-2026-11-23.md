# Library understanding backfill — started 2026-11-23

The user authorized starting the previously deferred backfill immediately.
The run started at **20:29 Pacific** on 2026-11-23 and completed at
**23:20 Pacific** that evening: **105/105 succeeded** after two bounded
summary-only retries. This is stage completion, not a semantic-accuracy claim;
see the [coverage and quality review](library-backfill-review-2026-11-23.md).

The frozen snapshot contains **105 ready documents: 93 emails, 11 RSS articles
and one file**. The earlier preflight counted 102; normal capture added three
documents before the actual snapshot. New captures after the snapshot continue
through ordinary processing and do not make this batch unbounded.

## Work performed

Each document goes through the existing `stage=all` understanding retry service
and the native Procrastinate worker. Original evidence is prepared from retained
raw/canonical content when no snapshot exists. This does not refetch sources,
re-embed documents or run a new provider capture. Work includes current independent
classification, multi-object extraction, validated named mentions/identity
projection and class-guided summaries.

- Classifier: D3 4B, `hermione-d3-8k`, **8192-token context**.
- Extractor and named-mention model: `numind/nuextract3:Q4_K_M`.
- Summary model: local `llama3.2:3b`; no hosted fallback is introduced.
- Finance: revision 2, money/payments/billing/financial-account scope.
- At most one backfill document is queued or running at once. Existing normal
  work is given a chance to drain before the next document is submitted; model
  calls use the application's existing interactive-priority admission control.

The walkthrough's sequential window limit was raised from 16 to **64**, and the
per-document deadline from 600 to **1800 seconds**, before freezing the batch
policy. This allows the existing long file to receive enough sequential windows
for classification/extraction/entities. It does not increase per-call context,
concurrent documents or model size. These limits remain configured after the
batch: automatically restoring the old limit would make the new policy-tagged
reports stale again. The previous private operator file is backed up.

These budgets permit full captured-source scans; they do not guarantee model
success or provider completeness. Partial/failed outcomes are retained separately.
Long-document summaries still use their documented balanced excerpt budget and
retain an explicit summary coverage flag.

## Supervision and recovery

A user-owned launch agent runs a checkpointed local controller independently of
the chat. A file lock prevents two controllers for the same run. State records
the frozen document list, policy, active run and completed outcomes. After a
controller crash/restart it observes the existing native run rather than blindly
requeuing; current successful results are skipped.

The controller waits for normal memory pressure before submitting new work.
Critical pressure sustained for five seconds or warning pressure sustained for
45 seconds can request cancellation of **only its own verified native job**.
Those documents are deferred and bounded retries are recorded; persistent resource
limits become a separate outcome. Application/user-owned runs are not cancelled.
Native deadlines/stalled jobs are monitored, backend outages are retried, and a
policy change pauses the batch instead of mixing definitions silently.

Source-unavailable, partial, failed, deleted and resource-limited results are
recorded rather than counted as successful analysis. The controller stops when
every snapshot document has an outcome. It does not send external notifications.

## Startup evidence and inspection

The first four documents were observed completing classification, object
extraction, entity analysis and summary stages with successful persisted outcomes;
the controller then queued the fifth. API readiness was HTTP 200. The worker
remains the existing single-slot native worker. No backfill queue existed before
launch and no additional worker/model process was provisioned.

Processing stages are visible in **Activity**. Private operational records are in:

`~/Library/Application Support/Hermione/Backfills/20261123-202926/`

- `progress.json`: aggregate counts and current document/stage.
- `state.json`: resumable per-document outcomes and source-generation metadata.
- `events.jsonl`, `controller.log`, `controller-error.log`: operational evidence.
- `inventory.json`: actual launch-time snapshot and model/budget policy.

The active pointer is `Backfills/active.json`. Launch-agent label:
`dev.hermione.backfill.20261123-202926`. The controller and its compact backend
helper are private operational scripts in that run directory. Cancellation
uses the existing native job manager with exact document/run/job/generation
checks; it does not stop the shared worker or Ollama service.

## Completion and recovery

Podman/container interruption paused the run at 47 succeeded, one interrupted
and 57 pending. At the user's request, the host controller was unloaded and its
automatic launch disabled. After a health check and explicit resume instruction,
the existing database/API/web/worker containers were restarted. Native job 36952
was verified against its document/run/request generation and dead worker, then
retried through the queue manager using the same job/run; no completed document
was requeued. The controller resumed with the same frozen policy and snapshot.

The first pass completed at 23:17 Pacific: 103 succeeded, two partial summaries,
no remaining active/pending documents. Each failed summary received one
sequential `stage=summary` retry; both succeeded by 23:20. Hash checks proved the
completed classification, extraction and entity JSON stayed unchanged. First-pass
failure evidence is retained, rather than hidden by final success.

Final checks: all 105 classification/entity/summary stages succeeded, 11 summaries
use explicit excerpts, and 49 documents reached an entity candidate cap. The long
file completed 16 classifier windows and 55 entity windows. Full scanned-text
coverage is not exhaustive extraction or a guarantee of model correctness.
The final controller was unloaded; its plist is retained as
`launch-agent.completed.plist` outside LaunchAgents. `active.json` and the run
checkpoint now say completed, and no further batch submission is scheduled.

The user authorized a next-step plan, not implementation. The
[revised pilot plan](../plans/generic-knowledge-supervised-pilot.md) is ready for
morning review: repairs and durable corrections precede suggested connections;
Teller/Privacy follow the shared confirmation lifecycle.
