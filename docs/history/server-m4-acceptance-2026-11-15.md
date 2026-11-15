# M4 local full-image acceptance — 2026-11-15

The final local acceptance run **passed all 14 checks**, including actual host
Ollama inference, note/URL/PDF ingestion, source-backed answers, restart
persistence and an exact-image source-deleted D4 restore. This is local
full-build evidence, **not published/private-GHCR pull acceptance or completion
of every D3/D4 gate**.

The selected Mac is an **Apple M4 Pro with 24 GiB host memory**. Its Docker
28.1.1 CLI and Compose 2.35.1 connect to **Podman Engine 6.0.2**, running Linux
arm64 in a Fedora VM with 4 CPUs and 10,386,673,664 bytes of memory. Docker
Desktop and a separate Docker Engine server were not tested. No runtime,
daemon, host model bind, SSH setting, registry credential or existing library
was changed.

## Exact images and install shape

| Component | Local image ID | Build source |
| --- | --- | --- |
| Backend | `sha256:86f84046bab5e7d6bf4ada086665f4dd2da0277976e7bad03e32d486dda628df` | `a73c0ae0d02fae72dfd40cbb4fbfb1e76b5f4dc8` |
| Web, after compatible dependency fixes | `sha256:4da850d485e93548d5d2f8eca95f4a22c7ce63fc4f5bdb61d684f7a75c0ed09c` | `c74d8f69448e2487e5168c915f515f81a7c930ef` |
| Postgres/pgvector | `sha256:ea96e1a928194d1e68177f53a4d05cf972ce6bbf2eeff6d7e94b447b95c6395c` | Existing pinned arm64 image |

The build worker reported a clean frozen full backend build, and identical
backend runtime inputs at the later web revision. These are the actual full
images, not the earlier `d5fb1db...` source-refresh smoke image. The earlier
image was used only for catalog reachability and local parser-code inspection;
an old web image was used only for a setup-only harness development probe.

The final report records local imported manifest aliases:

- Backend: `sha256:9aaf93a6a44135462bd4044eda7ab1d42ae9d69793b45180bc70f2fe07bb3ecf`.
- Web: `sha256:fadcda67e9dae3fdf4bbca6ed92eb3213bfc80248770394136b2d755b9e0abe5`.
- Selected pgvector index: `pgvector/pgvector@sha256:b513c48566e4777cd3370451400000c78eda6a08131d68f4c31d4a76f27bd8fd`.

The automatic `docker.io/library/hermione-m4-release-*` aliases in local inspect
output identify imported build output; they do not establish Docker Hub
publication or any GHCR digest. No Hermione image was pulled from or published
to a registry by this worker. Any future Hermione publication/pull must use
private personal `ghcr.io/sharatvisweswara/hermione-*`, never a work organization.

The source-free install payload comprised unchanged `compose.yaml`, `hermione`,
`provision.py`, `operator.env.example` and `backup_restore.py`, copied from the
build peer into a private temporary bundle. Payload hashes are in the final
report. The harness copies it again, selects exact local image IDs in
`release.env`, and changes only its private Compose copy to use
`hermione_m4_release_test`, a unique project and a local HTTP fixture. There are
no build contexts or application-source mounts in the running install.

Final source project: `hermione-m4-accept-1794736377-dd97f2`.
Restore project: `hermione-m4-accept-1794736377-dd97f2-restore`.
Only API/web publish dynamically allocated `127.0.0.1` ports; Postgres, migration,
worker and the synthetic HTTP fixture publish none. Setup provisioned private
mode-0600 operator configuration and preserved it on repeated setup. Migration
exited zero before the separate exact-image API/worker containers started.
Real liveness, model-catalog/worker/database readiness and nginx SPA serving
passed. Catalog probes alone are not counted as inference.

## Models and bounded cold-cache provisioning

Host Ollama already had both required models; no inference-model download or
model/dimension substitution occurred:

| Model | Digest | Stored size / dimensions |
| --- | --- | --- |
| `llama3.2:3b` | `a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72` | 2,019,393,189 bytes |
| `nomic-embed-text:latest` | `0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f` | 274,302,450 bytes / 768 dimensions |

Containers reached the unchanged host service through
`http://host.docker.internal:11434/v1` with the bundle's host-gateway mapping.
Generation and embedding calls were sequential, with Ollama explicitly selected
and no cloud fallback. Actual generated summaries and factual answers distinguish
this run from model-listing probes or static-vector fixtures.

The coordinator approved two bounded allowlists into a new private cache:

- **575,283,366 bytes**, verified in **26.4 seconds**, under a 600-second cap:
  [layout Heron](https://huggingface.co/docling-project/docling-layout-heron/tree/8f39ad3c0b4c58e9c2d2c84a38465abf757272d8)
  at `8f39ad3c0b4c58e9c2d2c84a38465abf757272d8` (171,764,371 bytes,
  Apache-2.0 metadata),
  [TableFormer](https://huggingface.co/docling-project/docling-models/tree/fc0f2d45e2218ea24bce5045f58a389aed16dc23)
  v2.3.0 at `fc0f2d45e2218ea24bce5045f58a389aed16dc23` (358,236,323 bytes,
  CDLA-Permissive-2.0 metadata), and the default Chinese torch
  [RapidOCR v3.8.0](https://www.modelscope.cn/models/RapidAI/RapidOCR/files)
  detector/classifier/recognizer, keys and font (45,282,672 bytes).
- **698,882 bytes**, verified in **0.9 seconds**, under a 60-second cap:
  `sentence-transformers/all-MiniLM-L6-v2` at
  `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` (Apache-2.0 metadata), only
  `config.json`, `sentence_bert_config.json`, `special_tokens_map.json`,
  `tokenizer.json`, `tokenizer_config.json` and `vocab.txt`. No transformer
  inference weights were downloaded.

Pinned manifests include each path, exact size and upstream SHA-256 or Git-blob
SHA-1. Download receipts additionally record every actual SHA-256. RapidOCR's
repository declares Apache License 2.0; **separate licensing/provenance clearance
for its upstream default `FZYTK.TTF` remains unverified**. The coordinator
authorized that font solely for this private test. No weights/font were placed
in Git, images or release artifacts; the temporary cache was removed afterward.

An exact-backend container with `--network none`, read-only cache, 2 CPU/4 GiB
limit, `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1` and
`DOCLING_ARTIFACTS_PATH=/var/cache/hermione/docling/models` ran the unchanged
normalizer and HybridChunker. Default torch RapidOCR, layout and TableFormer
remained selected. It produced canonical JSON, 357 normalized characters and
one page-1 chunk with the expected cabinet/code text. This is measured offline
PDF conversion/chunking, not a cache marker. The API/worker then used the copied
cache in their own fresh persistent volume.

## Ingestion, retrieval and persistence results

All fixtures are deterministic synthetic observatory content. Note and PDF text
exceed the app's 300-character summary-skip threshold. Note ingestion used the
synchronous API; URL and PDF used actual asynchronous API ingestion and the
independent worker. The URL was fetched from the disposable HTTP service, not a
live source. PDF bytes were uploaded through multipart HTTP.

| Source | Raw bytes | Normalized characters | Actual chunks / 768-dimension vectors | Generated summary characters |
| --- | --- | --- | --- | --- |
| Note | null, as designed | 363 | 1 / 1 | 149 |
| Local HTML URL | 635 | 491 | 1 / 1 | 126 |
| Small text-native PDF | 1,002, exact original hash | 357 | 1 / 1 | 145 |

All three statuses were `ready`, with nonempty normalized text and expected
fixture markers. The PDF had a canonical JSON object and page-1 citation anchor.
The note stores text in normalized content rather than raw bytes; its JSON
column can contain JSON `null`, which is not a canonical object.

Broad hybrid search returned the note and PDF; each of the three source-scoped
searches retrieved its expected document. Relevance cutoffs were unchanged.
Actual `/api/answer` generation correctly located the key in the violet cabinet
and returned code **7319**, with real structured source/chunk citations and
source titles in the answer. The response and citation text are retained in
the final report. Numeric bracket citations are not an API contract.

`stop`/`start` reran idempotent migrations and restored readiness. All document
IDs, chunk IDs, raw/normalized/canonical fingerprints, chunk/vector fingerprints,
summaries and operator-file bytes matched the original snapshot. A random
synthetic credential on a disabled connector was created in the API container;
a separate worker decrypted it before and after restart. Only a one-way token
fingerprint appears in evidence. No source polling or real credentials were used.
Fresh actual inference-backed search and answer passed again after restart.

## Exact-image D4 roundtrip

The unchanged D4 utility's SHA-256 is
`9c1183badf50ad2b74e11188b37796397e1bb591151252abf78c5a6ac325969c`.
It backed up the exact full backend/Postgres images with `COMPOSE_ENV_FILES`
selecting the same release and private operator files. The harness then removed
the source containers, database/parser volumes and complete operator/install
directory before restoring into a fresh project with an internal-only network.

Restored corpus fingerprints, document/chunk IDs and separate-worker credential
fingerprint matched exactly. Restored hybrid retrieval and citation loading
resolved all three documents using the real source Ollama query vector captured
before deletion. **This replays an inference-derived vector; it is not a fresh
model call after restore.** The unchanged utility intentionally gives the target
no external model access or published serving endpoint. No isolation was removed
to make the check pass; restored API/worker services remained off apart from
explicit one-shot read-only worker checks.

## Reproduction and retained evidence

Standalone tooling lives in `scripts/release_acceptance/`; it needs only host
Python's standard library and the existing Docker/Compose CLI. The focused
fixture/safety suite passed **4 tests**; Ruff check, Ruff format and diff checks
passed. No broad application suite was rerun by this worker.

Using a **new private parent directory** and the exact trusted source-free local
bundle described above:

```sh
python3 scripts/release_acceptance/provision_parser.py \
  --target /private/test/parser-cache --receipt /private/test/parser-receipt.json
python3 scripts/release_acceptance/provision_parser.py --tokenizer-only \
  --target /private/test/parser-cache/huggingface/hub \
  --receipt /private/test/tokenizer-receipt.json
python3 scripts/release_acceptance/offline_pdf.py \
  --backend sha256:86f84046bab5e7d6bf4ada086665f4dd2da0277976e7bad03e32d486dda628df \
  --parser-cache /private/test/parser-cache --report /private/test/offline-parser.json
python3 scripts/release_acceptance/run.py --bundle /private/test/bundle \
  --backend sha256:86f84046bab5e7d6bf4ada086665f4dd2da0277976e7bad03e32d486dda628df \
  --web sha256:4da850d485e93548d5d2f8eca95f4a22c7ce63fc4f5bdb61d684f7a75c0ed09c \
  --source-revision a73c0ae0d02fae72dfd40cbb4fbfb1e76b5f4dc8 \
  --web-source-revision c74d8f69448e2487e5168c915f515f81a7c930ef \
  --parser-cache /private/test/parser-cache --report /private/test/acceptance.json --restore
python3 -m unittest discover -s scripts/release_acceptance -p 'test_*.py' -v
ruff check scripts/release_acceptance
ruff format --check scripts/release_acceptance
```

The final machine-readable evidence is
[`acceptance.json`](../../scripts/release_acceptance/evidence/acceptance.json),
alongside parser/tokenizer receipts and the network-disabled PDF report.
The three earlier `development-*.json` reports are retained as **harness failures**:
runs 1–2 incorrectly required every document in one broad search, and run 3
invented numeric citation syntax despite a valid named/structured cited answer.
The first report also used SQL non-null as an insufficient canonical-object
probe; the final probe distinguishes JSON `null` from an object. No app behavior,
retrieval threshold or model changed to resolve these assumptions.

Final run exited zero with `outcome=passed` and `cleanup_succeeded=true`. Exact
project-label checks found no containers, networks or volumes for any of the
four development projects or their restore projects. Private temporary
operator keys/configuration, archive/dump and parser assets were deleted; images
and sanitized reports remain. SIGINT/SIGTERM and ordinary failures attempt the
same project-only cleanup. Abrupt process/host loss still requires inspecting
the recorded project, as with the D4 utility.

## Remaining gates

- Private GHCR publication, authenticated pulls and the released manifest/bundle
  digest are coordinator integration work; registry login was explicitly deferred
  until local checks completed.
- Separate-host authenticated SSH/browser/desktop-client acceptance is unperformed.
  Loopback HTTP and local nginx do not establish that transport/client result.
- Released-version upgrade, real Alembic-failure recovery and serving cutover are
  unperformed. This exact-image restore does not satisfy those D4 gates.
- This evidence covers the current M4 Pro/Podman runtime. Docker Desktop,
  a separate Docker Engine host and amd64 have no new acceptance here.
- PDF coverage is one small text-native page with warmed, recorded default assets;
  it does not establish scanned/multilingual/large-document throughput or font
  redistribution clearance.

No remaining gate was silently skipped or marked complete. No GitHub resource,
registry setting, shared plan, roadmap, MCP code, backup utility or app/deployment
source was modified by this worker.
