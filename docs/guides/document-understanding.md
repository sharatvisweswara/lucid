# Document understanding

The shared pipeline uses structured source fields and original acquired text to
classify content, extract lists of objects, and guide summaries. It applies to
captured notes/files/URLs, RSS, email, GitHub, Jira and Slack. Source acquisition
and capture rules stay in stream adapters. Class definitions and summary profiles
live in `src/hermione/understanding/registry.py`.

The active personal topics are **finance** and **travel**, with object extraction
for orders and actual travel reservations.
Finance covers money, payments, billing and financial-account activity. An order,
shipping or delivery update without financial details is Order, not Finance.
Travel includes immigration/visa,
passport and entry-permit applications, requirements and status updates. These
do not trigger a visa extractor or create destination fields. Engineering, work
issues and software releases are deferred. Cutoffs remain 0.5; context remains 8K.

## Local configuration

The walkthrough now uses the selected D3 4B alias `hermione-d3-8k` at **8,192
tokens**. The original Tev bootstrap recipe below remains available for a fresh
Tev installation; it does not describe the selected walkthrough classifier. Extraction uses
`numind/nuextract3:Q4_K_M`; summarization uses the normal configured LLM. There
is no automatic hosted fallback. The classifier is separate from email triage
and its fixed four-label shadow experiment.

With the source Tev model already cached in Ollama, prepare the app-specific
Tev variant without loading a model or downloading weights. This optional
historical recipe does not create `hermione-d3-8k` and is unnecessary for the
current walkthrough, where that D3 alias is already cached:

```sh
.venv/bin/python scripts/prepare-understanding.py --base-url http://127.0.0.1:11434
```

Set the API and worker's shared operator configuration:

```dotenv
UNDERSTANDING_ENABLED=true
UNDERSTANDING_BASE_URL=http://host.docker.internal:11434
UNDERSTANDING_CLASSIFIER_MODEL=hermione-d3-8k
UNDERSTANDING_CLASSIFIER_CONTEXT=8192
UNDERSTANDING_EXTRACTOR_MODEL=numind/nuextract3:Q4_K_M
UNDERSTANDING_TIMEOUT_SECONDS=90
UNDERSTANDING_RUN_TIMEOUT_SECONDS=600
UNDERSTANDING_MAX_WINDOWS=16
```

For host-native processes use `http://127.0.0.1:11434`. The endpoint is the
Ollama root, without `/v1`. Apply migrations before starting the updated backend
and worker. No legacy data conversion or backward-compatible deployment is
required. Enabling schedules analysis for newly processed or source-updated
documents; it does not launch a corpus-wide reprocessing job.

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
not participate in Hermione's admission control. Native classifier questions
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
For a document captured before evidence snapshots existed, **Analyze document**
prepares a snapshot on demand from retained original bytes (or retained canonical
parser output), then queues analysis. It does not use a generated display title,
cleaned email body or summary as the original. Preparation is limited to that
document and does not launch a backfill. If original content was not retained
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

Set `UNDERSTANDING_ENABLED=false` to stop new analysis. Pending runs stop when
claimed. Existing source documents and ordinary library access remain available.
Models are experimental; app correctness checks do not establish extraction
accuracy. Review finance and non-finance examples, especially wrong-kind IDs,
multiple parents, partial objects, and long-document coverage on the actual
runtime before broad activation.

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
the same 8K per-call context. Activity retains its processing steps. Enabling the
pipeline alone still does not start a corpus backfill.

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
Hermione rejects the old save and keeps the draft open.

An edit makes the old summary outdated. **Refresh summary** uses the saved view;
Hermione hides the old summary until a current refresh succeeds. Category filters
in Library and scoped retrieval use the same saved categories. These controls do
not confirm connections to other documents or start a library backfill.

See [correction implementation and verification](../history/understanding-corrections-2026-11-24.md)
for the current installation status.
