# Document understanding

The shared pipeline uses structured source fields and original acquired text to
classify content, extract lists of objects, and guide summaries. It applies to
captured notes/files/URLs, RSS, email, GitHub, Jira, Slack and financial sources. Source acquisition
and capture rules stay in stream adapters. Class definitions and summary profiles
live in `src/lucid/understanding/registry.py`.

The active personal topics are **finance** and **travel**, with object extraction
for orders and actual travel reservations.
Finance covers money, payments, billing and financial-account activity. An order,
shipping or delivery update without financial details is Order, not Finance.
Travel includes immigration/visa,
passport and entry-permit applications, requirements and status updates. These
do not trigger a visa extractor or create destination fields. Engineering, work
issues and software releases are deferred. Cutoffs remain 0.5; context remains 8K.

## Local configuration

For the example configuration, install the source classifier and extractor on
the selected Ollama server, then prepare the 8K classifier alias from the cached
source. Run the preparation script from the source checkout, pointing it at that
server's Ollama root:

```sh
ollama pull tev1:0.8b-mxfp8
ollama pull numind/nuextract3:Q4_K_M
.venv/bin/python scripts/prepare-understanding.py --base-url http://127.0.0.1:11434
```

The preparation script creates `lucid-tev-8k` from cached weights without
running inference. For a remote Ollama server, run the pulls on that server and
use its reachable root URL for the script. Summarization uses the configured
general LLM. There is no automatic hosted fallback. The classifier is separate
from email triage and its shadow experiment.

Set the API and worker's shared operator configuration:

```dotenv
UNDERSTANDING_BASE_URL=http://host.docker.internal:11434
UNDERSTANDING_CLASSIFIER_MODEL=lucid-tev-8k
UNDERSTANDING_CLASSIFIER_CONTEXT=8192
UNDERSTANDING_EXTRACTOR_MODEL=numind/nuextract3:Q4_K_M
UNDERSTANDING_TIMEOUT_SECONDS=90
UNDERSTANDING_RUN_TIMEOUT_SECONDS=600
UNDERSTANDING_MAX_WINDOWS=16
```

For host-native processes use `http://127.0.0.1:11434`. The endpoint is the
Ollama root, without `/v1`. Apply migrations before starting the updated backend
and worker. Understanding is required for ingestion; there is no opt-out switch.
The classifier, extractor and summary models must be reachable by the worker.

## When processing is complete

Receiving an input or fetching a provider page is not the same as completing its
processing. Lucid captures and indexes the input, then queues Understanding.
While that required analysis is queued or running, the document remains
`processing`; once its analysis run is bound, document detail reports
`processing_stage: "understanding"`. It becomes `ready` only after a complete report for its current
evidence is published with a current summary. Classification, named-entity
analysis and summary must succeed, as must extraction for each selected
extractable class. An empty successful extraction or no selected categories is a
valid no-findings result, not a failure. It does not certify that the model found
every fact.

If required analysis fails, is partial or is cancelled, the document is marked
`failed`, rather than ready. Inspect the analysis and Activity for the incomplete
stage, correct model, worker or source configuration, and use **Retry** in the
document detail or **Retry analysis** in Document understanding. A retry uses
retained evidence rather than fetching the source again.
If capture or indexing itself failed, use the document retry action to resume
ingestion. A new source version can supersede an in-flight analysis; the older
result cannot make the new version ready.

The upgrade retains genuinely complete results matching the current evidence and
summary. Older ready records without one return to `processing`; `lucid-migrate`
hands existing work or new backfill jobs to the dedicated `understanding` queue
after installing the queue schema. The ordinary worker serves that queue. Keep
it running with the required models available while the backlog completes.
Historical records and user corrections are retained. Records without usable
retained source material fail with a reimport message.

An interrupted historical Plaid placeholder superseded by the source's current
record is marked failed and cannot be retried; the retry endpoints return
`409 superseded_source_capture`. Open the current source record instead.

The runtime verifies that the selected classifier really declares the configured
context. The default downloaded Tev model has a 2K setting despite its larger
architectural capacity. Ollama 0.40.17 also caps Tev decision text/schema requests
at 64 KiB. Requests exceeding validated input limits use bounded overlapping
windows or report incomplete coverage; they are never silently treated as
negative class decisions. Window maxima are not calibrated document probabilities.

Model admission is coordinated through a shared, transaction-free database lock.
Interactive requests take priority over pending background calls. The feature
does not reset the server's global model settings or forcibly unload unrelated
models. It does not guarantee exclusion against unrelated applications that do
not participate in Lucid's admission control. Native classifier questions
run sequentially. Classifier and extractor requests set `keep_alive=0`, releasing
their own model after each request to reduce overlapping residency.

## Inspection and retry

Expand **Document understanding** in document detail to see selected classes,
objects grouped by class and parent, provider assertions and extraction outcomes.
**View source** shows supporting text or a structured source field. Category
badges show the selected classes. Model scores and source-processing diagnostics
remain available through the inspection API rather than the document panel.

An empty successful extraction means no matching objects were found. Failed,
not-selected, unknown, partial and cancelled are different outcomes. A field
occurring literally in a source does not independently verify its entity role
or parent binding. Source fields and extracted information are distinguished
on the object cards; association review is a separate workflow.

API inspection: `GET /api/documents/{id}/understanding`.
Retry analysis: `POST /api/documents/{id}/understanding/retry?stage=all`.
Use `stage=extraction` to reuse matching classification, or `stage=summary` to
reuse matching class/extraction results. Unavailable or configuration-mismatched
inputs return a conflict rather than silently running a different stage.
The source implementation also supports `stage=entities` and **Analyze entities
only**, without rerunning classification, summaries or embeddings. Migration
`d0f3a6b9c2e5` and the updated API, worker and UI were installed in the walkthrough
on 2026-11-23. Fresh deployments must apply that migration first. The named-entity section shows
accepted names, rejected candidates and original passage highlights. Names are
source-scoped unless explicitly matched to a curated identity. Lists are bounded
selections, not exhaustive inventories. Failed-window/partial coverage and retained
previous results are shown explicitly. URL destinations are removed from analysis
views, while original reader links remain available.
Normal reads omit raw responses; `?include_raw=true` includes private diagnostics.
The read-only MCP tool is `document_understanding(document_id)`.
Retries reuse captured evidence and do not refetch a source or re-embed its body.
For a document captured before evidence snapshots existed, required backfill or
**Analyze document** prepares a snapshot from retained original bytes (or retained
canonical parser output), then queues analysis. It does not use a generated display
title, cleaned email body or summary as the original. If original content was not retained
(for example, older summary-only Slack captures or notes without raw bytes), the
app explains that reimport is needed. Active source processing and queue/connection
failures have separate messages.
Newer source/config generations invalidate old in-flight publication. Activity
shows queue, classification, extraction, summary and final outcomes.

Class guidance combines all applicable profiles. Extraction can be empty or
failed while a source-based summary still succeeds. The short card summary is
requested without URLs. Summary coverage is recorded separately when a long
source exceeds the current summary budget. Long sources use balanced original
excerpts (beginning/end, supported quotes and distributed middle spans), not
just a fixed prefix. The exact included character spans remain inspectable.
Short card summaries also strip returned Markdown/raw URLs defensively; body
and longer abstract links are retained.

## Operations and limitations

Understanding is part of processing every input. Models are experimental; app
correctness checks do not establish extraction accuracy. Review finance and
non-finance examples, especially wrong-kind IDs,
multiple parents, partial objects, and long-document coverage on the actual
runtime.

Evidence versions and raw model diagnostics contain private content. They remain
in the application database and cascade with document deletion, never in Activity
counts or public reports. Captured Slack messages are now retained as source
evidence, replacing the earlier summary-only document policy; acquisition remains
bounded by the existing channel/thread/participation rules.

Cross-document association suggestions and their confirmation workflow are a
separate [supervised pilot](../plans/generic-knowledge-supervised-pilot.md).
Nothing in this feature automatically publishes new associations as facts.

The [2026-11-24 quality slice](../history/understanding-quality-2026-11-24.md)
adds registered role checks and source-field substring support. It is installed
in the walkthrough together with the correction workflow. Orders expose estimated totals
and authorization holds separately. Excluded dates/amounts/items and rejected
objects remain inspectable under **Details left out**, and source-field highlights
show the exact supported substring. A recognized summary contradiction uses
source-backed fallback wording and retains rejected prose in report metadata.
These bounded checks do not certify every fact or resolve cross-document identity.
Installation changes policy generations; coordinate targeted retries explicitly,
without automatically repeating the completed corpus backfill.

The explicitly authorized [2026-11-23 library backfill](../history/library-backfill-2026-11-23.md)
completed all 105 runs through normal analysis jobs, including two summary-only
recoveries. The [coverage/source review](../history/library-backfill-review-2026-11-23.md)
records excerpted summaries, candidate caps and observed quality issues. The
walkthrough uses 64 sequential
windows and a 1800-second document deadline for the long existing file, retaining
the same 8K per-call context. Activity retains its processing steps. This is a
historical backfill record, separate from the required-analysis upgrade above.

Local build/model/UI evidence: [2026-11-22 acceptance](../history/document-understanding-2026-11-22.md).


## Correct categories, details and names

Open **Document understanding** and choose **Edit categories**, **Edit order /
travel reservation details**, or **Edit names**. Leave every category unchecked
when none fits. Clear a field to leave it unspecified. Detail editors support
adding/removing entries and moving a child to another parent or a new item.
Read the original content alongside the edit, then save. Saving alone runs no
inference. Adding an extractable category can explicitly **Save and extract
details** for that category only.

Saved edits take precedence over compatible reanalysis. When an edited object
cannot be matched safely after a retry, the saved view stays visible; **Model
results** exposes the new result separately. New source content or incompatible
schemas require review. **Your edits** shows before/after values and **Undo edit**.
If another save or analysis changes the document while the editor is open,
Lucid rejects the old save and keeps the draft open.

An edit makes the old summary outdated. **Refresh summary** uses the saved view;
Lucid hides the old summary until a current refresh succeeds. Category filters
in Library and scoped retrieval use the same saved categories. These controls do
not confirm connections to other documents or start a library backfill.

See [correction implementation and verification](../history/understanding-corrections-2026-11-24.md)
for the current installation status.
