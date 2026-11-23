# Generic document understanding: local integration acceptance

Date: 2026-11-22. The approved design is implemented as an **opt-in feature**
with an **8,192-token classifier context**. Local technical acceptance passes.
The installed walkthrough app/backend were not replaced or enabled. No personal
corpus-wide processing, hosted inference, new model download, GitHub action or
registry publication occurred in this integration pass.

The user explicitly requires no backward compatibility or preservation of old
development data. There is no legacy evidence conversion, backfill, compatibility
API or deployment bridge. Immutable source versions protect the correctness of
new analysis and source anchors, rather than preserve an old installation.

## Implemented behavior

- One source envelope carries allowlisted structured fields, original acquired
  text parts, provider assertions and acquisition coverage. Notes, email,
  Jira/GitHub, Slack, RSS/URL and parsed-file paths supply it. Email display
  cleanup and generated summaries are never the extraction source. Canonical
  page locations are attached only where the source span can be mapped.
- A static registry supplies topic facets and commerce orders, reservations,
  releases and work issues. Independent Tev scores select any applicable classes;
  structured provider types also retain their declared applicability. The shared
  engine contains no finance-specific or source-specific semantic dispatch.
- NuExtract returns arrays with nested children. Strict shape/number/identifier
  validation, scoped exact merging, source anchors, missing identity and
  conflicting provider/model values remain inspectable. Literal occurrence does
  not verify an entity role or parent binding. Outputs remain attributed claims.
- Class-composed summaries use original evidence, including balanced bounded
  excerpts for long sources. Empty or failed extraction does not block a source
  summary. Card summaries remove links; body and abstract links remain usable.
- Native Procrastinate jobs and evidence/policy/request-generation fencing make
  runs durable. Completed stages checkpoint before later work. Selective retry
  can rerun extraction or summary without refetching, re-embedding or redoing
  matching classification. Model calls run outside application transactions.
- Cross-process model admission coordinates background and interactive use;
  classifier questions run sequentially. Tev/NuExtract requests use
  `keep_alive=0` to reduce overlapping model residency. Unrelated applications
  remain outside this coordination.
- Document detail shows class groups, parent/child objects, inline source
  highlights, conflicts, coverage and honest empty/failed/partial states. Thin
  API and read-only MCP adapters expose the same service. Activity records stage
  and final outcomes. Cross-document association generation/confirmation remains
  a separate, unimplemented pilot.

## Actual local model checks

Runtime: M4 Pro, 24 GiB host memory, Ollama 0.40.17. Cached models only:

| Capability | Model / identity |
|---|---|
| Classifier | `hermione-tev-8k`, derived from cached `tev1:0.8b-mxfp8`; source digest `c96262240cf8b0ab43f7bf28d70d7c90097aea66a1a9471331bb0a2890e4bf71` |
| Extractor | `numind/nuextract3:Q4_K_M`; digest `d688f2bc1405353a3fbf8e48bbbff45a49c79f81a6111adc6d2a09739cebbf91` |
| Summary | Existing local `llama3.2:3b` |

The alias was created from cached weights with `num_ctx=8192`, without loading
or downloading during preparation. Container metadata access separately verified
that the host model declares the decision capability and 8,192-token setting.

| Authored synthetic example | Actual result |
|---|---|
| Two orders, four items | `001-A`: Ceramic Mug ×2 and Desk Notebook ×1, total 36 USD. `002-B`: USB Cable ×1 and Screen Cloth ×2, total 24 USD. Both IDs and all four items remained grouped correctly. Merchant stayed null. Summary retained both IDs/totals. |
| Mixed travel + software release | Harbor Hotel reservation `BK-009`, traveler Alex, December 3–5, plus Cedar `2.4.1` and both changes. Extracted separate reservation/release objects; summary covered both. |

The first example also selected extra reservation/work-issue classes, whose
extractors returned successful empty lists. This is retained evidence of routing
imperfection, not a perfect-quality claim. The two examples do not estimate real
corpus precision, recall or semantic binding accuracy.

### Memory finding and recovery

The initial two short examples completed, then a longer classification attempt
was cancelled by the experiment's host-pressure guard at 38.93 seconds: pressure
changed to warning and swap grew approximately 546 MiB. The resident model list
included the existing summary model, Tev and NuExtract. The failed attempt is
retained in raw evidence.

The application runtime was changed to release its classifier/extractor after
each native request (`keep_alive=0`), preserving context, models and class
instructions. A same-source 11,033-character follow-up completed in 6.71 seconds
with normal pressure and zero swap growth; its token counts were below 2K, so
that alone did not demonstrate expanded-context use.

A separate 24,453-character classification-only check then completed seven
independent questions in 12.37 seconds. Native input counts were
3,919/3,921/3,920/3,943/3,937/3,937/3,935 tokens, with observed context 8,192,
normal pressure throughout and zero swap growth. This proves use beyond the
old 2K setting; it does not establish full-8K worst-case or 256K performance.
No larger classifier or additional extraction run was necessary.

Raw synthetic inputs, responses, native counts, pressure samples, the initial
stop and both follow-ups are retained in
[the evidence directory](document-understanding-2026-11-22/sha256.json), with
checksums. These contain authored examples, not personal emails.

## Verification

Final regression commands and outcomes:

```sh
TEST_DATABASE_URL=postgresql+psycopg://hermione:hermione@127.0.0.1:19432/hermione_understanding_test \
  .venv/bin/python -m pytest -q --tb=short --maxfail=4
# 817 passed, 2 opt-in live tests skipped, 38.84 seconds

(cd web && npm test -- --run)
# 218 passed across 45 files

.venv/bin/python -m unittest discover -s scripts/mcp_remote_tests -p 'test_*.py' -q
# 11 passed; discovery includes the nineteenth tool, document_understanding

.venv/bin/ruff check src tests scripts/prepare-understanding.py
# passed
npm --prefix web run lint
# zero errors, two existing warnings
web/node_modules/.bin/tsc --noEmit -p web/tsconfig.app.json
# passed
```

New Python modules/tests/migrations and preparation script also pass Ruff format
checks; whitespace checks pass. The backend suite retains one existing Activity
AsyncMock coroutine warning. An earlier full pass exposed a tuple/list sorting
bug in long-summary excerpt merging; the regression failed before correction,
then the full suite passed. A final concurrent retry/publication regression
proved the prior code could overwrite a queued retry with an older succeeded
result. Row-locking the publication fence fixed it: the old path fails that
regression, the corrected 30-test understanding suite passes, and the final
817-test backend suite passes. Fresh/repeated migration coverage includes
both new evidence/run migrations and native Activity integration.

Rendered acceptance used installed Playwright because the Browser plugin was
unavailable. A disposable real API and native worker processed synthetic notes
against a loopback protocol fixture replaying the recorded actual local outputs;
this was **not another inference/quality run**. Checks passed for two grouped
orders, the correct `001-A` source highlight, classification details showing
8,192, summary-only retry, full retry with visible running status, mixed classes,
Activity outcomes and 1440/1000-pixel layouts. No browser console errors occurred.
Only the owned fixture processes were stopped; no personal connectors ran.

## Built artifacts

| Artifact | Identity |
|---|---|
| Backend | `hermione-understanding-backend:20261122`, arm64, `sha256:ae0270ccdd1f2e1db22986af7f1aa3c2a89c14645167996e97046be1d354c340` |
| Web | `hermione-understanding-web:20261122`, arm64, `sha256:c88bac954643b42a481a25bce9ea7137e9d379c71a059284c5f98e1e6feec2b4` |
| Tauri | `src-tauri/target/release/bundle/macos/Hermione.app`; executable SHA-256 `4b84ed4b7d096104ab21899846f1981b55c010ebcc42f29cd268fe25d7a6ef75` |

The local images are explicitly **source/static-layer refreshes over the existing
cached frozen backend and nginx images**, built using Podman with no network.
They are not clean dependency rebuilds or published releases. No dependency
lock changed. An initial Buildx attempt could not resolve the engine-local base;
Podman's local cached-image path succeeded without a registry pull.

The final backend image exactly matches all 128 host Python source/migration
files: combined SHA-256
`24830aa75d9d2a4fccf6d393bb48b742e73d7343ee9744aee057223118980eb4`.
Its actual runtime imports API/task/understanding modules and executes the fixed
long-source excerpt helper in a network-disabled disposable container. A separate
metadata-only container probe reaches host Ollama without inference. The built
web image serves `/library` as HTTP 200 on a temporary loopback port; its fixture
was removed. Tauri was built offline from the production frontend bundle, with
the existing large-JS-bundle warning. The running installation was not closed.

## Remaining work and limits

- Installation/activation was subsequently authorized and completed below.
  No automatic corpus-wide processing or backfill occurs.
- Inspect a representative mix of original sources to tune class cutoffs and
  summary usefulness. Current cutoffs are initial settings, not calibrated risk
  guarantees. Long-summary quality and full-context worst-case resource behavior
  need observations beyond unit/technical checks.
- A new complete backup/restore roundtrip, released-image inference and remote
  deployment acceptance were not rerun for these schema additions. Ordinary
  migration/source identity checks are complete.
- No automatic association matching or factual graph projection was added.
  Semantic field roles and parent binding remain unverified even when their
  strings occur in the source. The later association pilot still requires
  confirmation before treating new relationships as facts.


## Authorized installation and live check — 2026-11-22

The user subsequently authorized updating the app/backend, enabling the pipeline
and relaunching Hermione. The installed `hermione-walkthrough` Compose project now
uses the backend/web image digests above. Shared private operator settings enable
Tev at 8,192 tokens and NuExtract3 Q4_K_M on host Ollama; the existing summary
provider remains local `llama3.2:3b`. No model download or hosted inference was
needed. Migrations advanced from `a6c8d0e2f4b6` through `b8d1e4f7a2c5` to
`c9e2f5a8b3d6` with exit zero before API/worker/web restarted.

The first desktop launch exposed incomplete bundle signing: the compiler had
signed the executable, but the bundle lacked its resource seal. Applying a local
ad-hoc bundle signature fixed it; strict deep verification now passes. Both the
built and installed app contain signed executable SHA-256
`273f82e0a8d1a0184ca273b0df12521c21ee5492bb2153e04e748ab9b7fa362e`
(the pre-install compiler hash above is retained as build evidence). The installed
app at `/Users/sharat/Applications/Hermione.app` is registered with macOS and
running as PID 87098. A duplicate diagnostic instance was closed. Orca/native
control was unavailable; no native UI interaction/content inspection is claimed.

A single temporary authored two-order note went through the **actual installed
API, native worker and local models**, without the recorded-response fixture.
Its understanding run succeeded in 16.399 seconds, retained both order IDs and
all four grouped items, and published a generated summary. The temporary note,
its derived data and five newly created unreferenced test entities were removed;
pre-existing/shared entities were untouched. Cleanup's first helper used the
wrong API entity-key name; cleanup was corrected without repeating inference.

Actual API and worker settings both report understanding enabled and context
8192. Liveness/readiness return HTTP 200 after the check; observed host pressure
before/after was normal. Private installed configuration and the installation
receipt live beside the existing walkthrough bundle. No full-corpus reprocessing
was triggered. New processing and relevant source updates use the enabled
pipeline; the remaining work is representative quality observation and the
separate association pilot, not installation.


## Analyze action correction — 2026-11-22

The installed app exposed a gap: pre-snapshot documents displayed **Not analyzed
yet** and offered Analyze, but the endpoint rejected missing evidence with 409;
the UI replaced that cause with a generic backend-availability message. The
backend was healthy. No private message body was needed to diagnose the issue.

Analyze now snapshots retained original content for the requested document and
atomically persists evidence plus the native analysis job. Email uses its retained
selected MIME bytes and allowlisted original headers, with deterministic HTML
conversion in its stream adapter. Parsed files use retained canonical output;
plain text/notes use original bytes. Generated display text/titles and summaries
are never used as a substitute. Missing originals (including summary-only old
Slack captures), active processing and source changes during preparation remain
explicit conflicts. Concurrent requests coalesce; preparation runs outside the
application transaction. There is no provider refetch, re-embedding or bulk
backfill. UI errors now distinguish original availability, stage inputs, worker
queue availability and connection failures.

Verification: **825 backend tests pass, two opt-in tests skip**; **223 frontend
tests pass**. The existing Activity AsyncMock warning and two existing lint
warnings remain. Ruff, TypeScript, production frontend, Tauri build, strict local
bundle signing and whitespace checks pass. New regressions cover plain/HTML
email originals versus cleaned display content, duplicate requests, unchanged
summaries until analysis executes, missing originals, parsed canonical content,
notes, active source work and concurrent source changes.

The rendered flow used Playwright because the Browser plugin was unavailable:
a real isolated API/native worker and local model protocol doubles processed an
authored pre-snapshot email. Analyze returned 202, reached complete, displayed two
orders and the correct `001-A` original-source highlight. A display-only note
returned 409 and the specific reimport explanation. Desktop 1440×1000 and narrow
1000×800 views passed, with no relevant console errors. This check exercised
behavior, not new model quality; the original recorded synthetic extraction was
replayed. Owned fixture processes were stopped.

The correction was installed in the existing walkthrough API/worker/web and the
signed desktop app was relaunched. Operator configuration, including the enabled
8K pipeline, is unchanged. Updated local cached-source/static image identities:

- Backend: `sha256:08c3a4ae687cc696a6587dd3e0917470c289f9f80bda40da8277f273a149f5f0`.
- Web: `sha256:0f85f13865688e80f060f11969a8d9154bf7638fcd6cf4739714867408e2ecf3`.

Private installation receipt and validation artifacts retain the exact build and
process identities. No personal document was auto-analyzed as a verification
step; the next explicit Analyze action prepares that selected document.


## Personal-topic scope and immigration/visa travel — 2026-11-22

The user deferred engineering, work issues and software releases. These classes,
extraction schemas and summary profiles were removed from the active registry.
Jira continues to capture original structured fields/prose but no longer declares
or emits work-issue assertions. The generic provider-assertion machinery remains
covered using an active reservation example. Current-policy inspection suppresses
superseded reports, preventing retired labels/objects from remaining visible as
current results; there is no bulk corpus reanalysis.

Active classes are finance, travel, commerce orders and travel reservations. Travel
now explicitly covers immigration, visas, passports, entry-permit applications,
requirements and status updates. Its summary profile emphasizes purpose, status,
requirements, deadlines and next steps. Visa/immigration documents alone are not
reservations. No visa extractor, country/destination field or semantic engine
branch was added. Cutoffs remain 0.5 and classifier context remains 8K.

Verification: **827 backend tests pass, two opt-in tests skip**, and all nine
Understanding UI checks pass; Ruff, formatting and whitespace checks pass. New
regressions cover the four-class scope, visa-only topic routing with zero
extractor calls, and suppression of prior-policy labels/objects. Original source
and generic assertion tests were adjusted to active personal classes.

A scoped local Tev check on the user-identified original visa email scored travel
0.8444, finance 0.3008, order 0.3199 and reservation 0.2883. The update was then
installed as backend image
`sha256:b0933f9a4a975d1da12b20f267d642f24bab59ef6fe35a7a11f29a2455fb20d5`
using the cached runtime, with operator settings unchanged. The actual native
worker reanalyzed only that email: succeeded, **Travel only**, no extraction
classes or objects, and a successful travel-guided summary. API readiness passed
and Hermione was relaunched to refresh cached results. No hosted call, model
provisioning, new frontend build, or bulk backfill was needed. These scores are
observations, not a calibrated accuracy claim.
