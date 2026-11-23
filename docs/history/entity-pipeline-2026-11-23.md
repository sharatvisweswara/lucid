# Validated entity pipeline: implementation and comparison

The shared understanding pipeline now implements **URL-free original text →
candidate extraction → rejection/validation → identity resolution**. It is
At the comparison checkpoint it was implemented and tested in source, before
walkthrough installation or live migration; no library backfill was run.

**Subsequent authorized installation:** the app and backend were updated and
relaunched later on 2026-11-23. The migration is installed; backfill remains
deferred. The initial comparison boundary above is retained as experiment history.

## What changed

The model receives original evidence with URL destinations removed and link
labels preserved. Original source text, clickable reader links and offset mappings
remain intact. The shared path is independent of document topic or input mode;
it does not require a finance/travel classification to find named mentions.

NuExtract3 Q4_K_M extracts up to eight candidates per overlapping 6,000-byte
window at an 8K runtime context, using a native constrained schema. A candidate
must survive shape, explicit non-entity, literal source and semantic checks before
graph publication. A second constrained request verifies kind/role; it uses the
same model, not an independent authority. Accepted names cite original source
spans. If a copied quote was reformatted, actual source context can be recovered
only for a unique exact name occurrence, never an invented or ambiguous name.

Identity is a separate deterministic step. A spelling match creates a
document-local name cluster unless an explicit alias or a uniquely user-curated
canonical name resolves it. Identical names in unrelated documents do not silently
become the same person. Fuzzy associations and factual confirmation remain
separate pilot work. Idempotent publication replaces generated joins and reconciles
navigation under source, policy and request-generation fences.

The UI exposes named mentions, kinds/roles, source passages, rejection reasons,
coverage, source-local identity and entity-only retry. Raw model responses are
omitted from ordinary API reads. The API, MCP and graph results expose scope.
Same-input retries with complete model failure retain the last successful
validated names rather than erasing them. A stale result cannot replace the graph.

## Comparison design

The comparison reuses the **same frozen 24 original documents** as the
[previous spike](../future/entity-extraction-spike-2026-11-23.md), plus **eight
fresh originals** selected before evaluation: six emails and two RSS articles,
excluding the previous cohort. No new source sync or summary-as-original input
was used. The baseline's 16,000-byte source-view budget is held constant for
comparison: 21/24 previous sources and 7/8 fresh sources fit completely; the
remaining four are explicitly sampled original excerpts. Normal core processing
uses its configured full-source window budget, not this comparison excerpt helper.

The real model is cached `numind/nuextract3:Q4_K_M`, digest
`d688f2bc1405353a3fbf8e48bbbff45a49c79f81a6111adc6d2a09739cebbf91`.
There were no D3 classification calls, model downloads or hosted calls in this
comparison. Private input/output evidence stayed outside Git. Evaluation ran
in a disposable backend process; no real-document graph identities were written.
Identity behavior was exercised against the isolated test database.

| Measure | Earlier URL-free NuExtract | New pipeline, same 24 | New pipeline, fresh 8 |
|---|---:|---:|---:|
| Documents with valid bounded model responses throughout | 21/24 | 24/24 | 8/8 |
| Original-source coverage complete | 21/24 input views | 21/24 | 7/8 |
| Accepted, source-anchored mentions | 125 literal-mapped candidates | 191 | 47 |
| Rejected candidates | Not a semantic rejection pipeline | 73 | 17 |
| Median model request time per document | 5.47 s | 9.43 s | 9.12 s |

These are **not precision/recall scores**. Earlier mapping checked literal support,
not semantic correctness, while the new count includes validated mention spans
across multiple windows. Repeated names at different spans can count separately.
Candidate limits, schemas, instructions, windowing, context and verification all
changed; this is a pipeline comparison, not an isolated model ranking. The larger
accepted count does not itself prove better extraction.

All 54 final windows completed without model/protocol failure. Four document
reports are partial because the comparison sampled their source, not because
inference failed. Sixteen documents reached the eight-candidate limit in at least
one window. A completed scan is not an exhaustive entity inventory; the UI says
that explicitly. Final retained responses support 105 distinct requests totaling
about 504 seconds of request time. Wall time additionally includes admission,
resource checks and development iterations.

## Observed quality changes

These are agent spot checks, not independently adjudicated human gold.

| Case | Earlier issue | New result |
|---|---|---|
| Delivery notification | Historical graph included `u001` as an organization and a phone as a location; earlier fresh extraction still admitted contact details | Keeps the actual merchant and recipient; rejects contact details. URL-only `u001` cannot become a supported name. |
| Visa application | Application ID became a product/project; reject-aware prototype still promoted a generated date | Rejects the application ID, date/time and contact address; retains the named visa service. |
| Order notification | References and broad shopping categories became named products | Rejects the reference; known category mistakes disappear in this case. The merchant survives source-context recovery. A promotional “Black Friday Deals” event still slips through. |
| Netflix AI article | Earlier URL-free NuExtract hit the output cap; Llama mistyped Memory Hub and generic LLMs | All four windows complete; Memory Hub, MemberLLM and AI Discover are products, Netflix an organization; author roles are available. Incidental acknowledgments remain overrepresented. |

Across 32 documents, 90 rejections comprise 24 identifiers, 14 contact addresses,
18 generic categories, 17 dates/amounts, three phone numbers, 13 unsupported-evidence
candidates and one boilerplate candidate. These are **rejection decisions, not 90
independently proven corrections**. A real name can be rejected when its quote or
role is inadequate.

The fresh cohort confirms remaining limitations: one broad shopping category is
still accepted as a product; promotional headings recur as events; footer services
can be retained; and technical articles still show questionable provider/purchaser
roles and incidental people. This implementation substantially improves the
reported regressions, but it does not make every named mention correct. Class
object fields are not yet used to propose additional role candidates, and there
is no new fuzzy identity matcher.

## Development changes and resources

The first implementation run was stopped after 18 cases when the known order
case revealed that a reformatted source-header quote lost a genuine merchant.
Unique literal source-context recovery was added after reviewing only the first
three known cases, before inspecting fresh outputs. Exact matching prior requests
were reused; changed requests were evaluated. All initial outputs are preserved.
There are 115 recorded attempts overall: 114 successful and one interrupted.

After inference, revision `grounded-mentions-v3` separates processing completeness
from bounded candidate selection. Reaching exactly eight names now sets a
selection-limit flag rather than falsely claiming a failed source scan. No model
prompt or response changed in that amendment. An offline replay of the final code
reused all 105 exact request hashes with **zero network calls**; a missing request
would have failed instead of invoking a model. The inherited runner's
`protocol.json` contains unused prototype fields; `implementation-protocol.json`,
frozen core sources and exact native request payloads describe this comparison.

On the M4 Pro 24 GiB host, the resumed trace records normal pressure in 659/682
samples and warning pressure in 23 samples. Swap starts at 7,124 MiB, peaks at
7,212.56 MiB and ends at 7,148.56 MiB. Background Hermione activity loaded Llama
during the run; peak summed Ollama-reported allocation was about 5.28 GiB,
including both models, with NuExtract reporting about 3.10 GiB at 8K. These are
allocation metadata, not exclusive physical RAM or process RSS. No CPU/GPU
utilization percentage was measured. Initial cached application-model residency
caused a bounded preflight wait; unrelated models were not forcibly unloaded.
The run completed, but warning pressure means the heavier pipeline should still
be throttled for the deferred overnight backfill.

## Verification and deployment boundary

- Full backend suite: **848 passed, two opt-in skips**. One existing Activity
  AsyncMock warning remains. The final extended entity suite passes **21 tests**,
  including source changes during inference, transient failure retention,
  source-local identity, ambiguous curated names, idempotence, strict response
  validation, cancellation, Unicode anchors and window coverage.
- Frontend: **225 tests across 45 files passed**; TypeScript passed; lint has zero
  errors and the same two existing warnings. Passage text mounts only when opened.
  Production Vite build passed with the existing bundle-size warning.
- Ruff source/tests/spike/new-migration checks and formatting passed. Migration
  coverage in the full suite upgrades through the new head using owned test DBs.
- No walkthrough restart, deployment, live migration, source sync or backfill was
  performed. Apply `d0f3a6b9c2e5` before deploying this API/worker/UI revision.
  Existing stored entities are not silently reevaluated.

Private original inputs, native requests/responses, source mappings, frozen code,
resource samples and a readable review page are retained in
`~/Library/Application Support/Hermione/Experiments/entity-pipeline-2026-11-23`.
The private archive receipt records hashes; none of those email bodies, IDs or
model outputs are committed to the repository.
Verified archive: 44 files, 1,475,597 bytes, SHA-256
`c1cae789108c7c694efddc1080a82e9da608bd0b4c9aa6b6ee91d971d16efbb3`.

## Authorized installation and completed-branch integration

The user requested installation, relaunch and merging all completed work into
main, leaving backfill for overnight. Three completed branches were still outside
the feature branch and were integrated before installation: email body-link
rendering (`e72a890`), legacy entity evidence guardrails (`09e5e43`), and generated/
historical summary-link cleanup (`e0a73e8`, including `f2bcfb9`). The summary merge
retains both evidence validation and the comprehensive link sanitizer. Class-guided
summaries and the new entity path remain intact. Both generated summary fields
are link-free; original source body links remain clickable. Integration corrected
the older abstract-link test expectation and waits for asynchronous popover focus
restoration instead of asserting before it completes.

Combined checks: **957 backend tests pass, two opt-in skips; 250 frontend tests
pass**. TypeScript, source/tests Ruff and frontend lint pass with the existing
Activity test warning and two existing frontend lint warnings. Production web
and Tauri app builds pass with the existing JS bundle-size warning.

Installation reuses the installed linux/arm64 dependency runtime because its
`uv.lock` hash exactly matches the repository. New source, migrations and startup
scripts are copied into a local backend image; the final built static assets are
packaged into the existing nginx runtime. This is a local source-layer update,
not a newly published release or new dependency build. The BuildKit container
could not resolve engine-local image IDs, so the Podman-native builder used verified
local tags. The web image uses a separate static-assets context because the main
Docker context intentionally excludes `web/dist`.

The walkthrough now uses:

- Backend: `sha256:b23aa19adaf9fb545149dc7b8084b28e79ad64c322ae5e2190ab985cfd89a032`.
- Web: `sha256:9ff177a41189c80bf4dcbf71ba5222efae893dd7c757eebab5793ec1cf8de6d0`.
- Source implementation revision `fcedc55`; integration-test correction `f7979e1`.
- Existing cached D3 4B alias `hermione-d3-8k`, context 8192, replacing the still-
  configured Tev alias in both API and worker. NuExtract/summary settings remain.
- Alembic head `d0f3a6b9c2e5`; the identity-scope column is present.

API and worker each match the repository's complete 101-file Python source hash
`44504f388dff6401fd2b01a880a01d9142605b0328edaffe3c82702f95fce8b2` and report
understanding enabled, `grounded-mentions-v3`, D3 and 8192. The classifier check
reads native model metadata without inference. Liveness, readiness, bootstrap
and the static web endpoint all return HTTP 200.

The app at `/Users/sharat/Applications/Hermione.app` is locally ad-hoc signed;
strict deep bundle verification passes. Installed/built executable SHA-256 is
`ebba829854717b642fd2e35f4c586977b1b1b25d687ac57ec259cd12c8b361b3`.
The relaunched process was observed as PID 86998. No native rendered-content
walkthrough is claimed. Previous app and operator/release configuration are kept
in a private installation backup. No hosted call, model download, personal-document
analysis or bulk backfill was invoked for installation checks. Normal enabled
processing remains available; existing-library backfill is deferred, not scheduled
by this update. Private receipts and probes live beside the walkthrough bundle.
