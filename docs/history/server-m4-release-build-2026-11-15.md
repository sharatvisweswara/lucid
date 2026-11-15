# M4 full frozen release build — 2026-11-15

## Scope and identities

D3 now targets the current Apple M4 Mac, linux/arm64 containers on the configured Podman VM,
and private packages only at `ghcr.io/sharatvisweswara/hermione-backend` and
`ghcr.io/sharatvisweswara/hermione-web`, belonging to personal private repository
`sharatvisweswara/hermione`. No settings, workflows, tags, images, package
visibility or credentials were written remotely by this worker.

Implementation commit: `a73c0ae0d02fae72dfd40cbb4fbfb1e76b5f4dc8`.
Compatible frontend lock and verification refinements:
`c74d8f69448e2487e5168c915f515f81a7c930ef`.

| Local image | Image/config ID | Platform | Labeled source revision |
| --- | --- | --- | --- |
| `hermione-m4-release-backend:a73c0ae` | `sha256:86f84046bab5e7d6bf4ada086665f4dd2da0277976e7bad03e32d486dda628df` | linux/arm64 | `a73c0ae0d02fae72dfd40cbb4fbfb1e76b5f4dc8` |
| `hermione-m4-release-web:c74d8f6` | `sha256:4da850d485e93548d5d2f8eca95f4a22c7ce63fc4f5bdb61d684f7a75c0ed09c` | linux/arm64 | `c74d8f69448e2487e5168c915f515f81a7c930ef` |

The final images remain locally available for the acceptance worker. The backend
source is unchanged by the second commit. An automated network-disabled check
compared all 118 backend source, lock, migration and Docker-script files against
Git blobs from the labeled commit; every SHA-256 matched. The final images were
built from clean committed trees; documentation evidence is a later commit.

Local Docker image IDs are not published registry manifests. BuildKit's local
metadata records platform and output descriptors, but its Docker-export provenance
fields are empty: no signed or remotely verified provenance/SBOM claim follows.
The publication workflow requests actual provenance/SBOM attestations separately.

## Full pinned build and failure diagnosis

Actual engine inspection: macOS 26.5.1 (25F80), arm64 host; Docker CLI
28.1.1 / API 1.44, Compose 2.35.1 and context `default`, connected to Podman
Engine 6.0.2 (`b28edb9ad70ce4317dc762ee9ce0a6d081d154e9`) on Fedora 44 arm64,
kernel 7.1.3-200.fc44.aarch64, crun 1.28 and overlay storage. The API reported
four vCPUs and 10,386,673,664 bytes of RAM. The initial Docker Desktop assumption
from older evidence was incorrect; no Docker Desktop runtime acceptance is
claimed. BuildKit built Dockerfiles and the Podman-compatible API ran images. A dedicated
builder `hermione-m4-d3-20261115` used the existing pinned BuildKit image,
`cpu-period=100000`, `cpu-quota=200000`, memory 6 GiB and
`[worker.oci] max-parallelism = 2`. It did not change the default Docker context,
selected builder, other builders, shared Postgres or services. Only this builder
was stopped afterward; its cache remains available. Builds and model inference
were coordinated sequentially with the acceptance worker.

The first actual frozen Dockerfile build failed at `uv sync --frozen --no-dev`:
cryptography 48's Cargo.lock is version 4, while Bookworm's Cargo cannot read it.
The old Dockerfile forced a source build through `UV_NO_BINARY_PACKAGE`.
The existing uv lock already contains hashed compatible arm64 manylinux wheels.
The fix removes the source-only override and unused compiler installation,
retaining Python's pinned Bookworm index, uv 0.13.8, and the entire Python lock.
[Cryptography documents its Linux wheels and Bookworm Rust limitation](https://cryptography.io/en/latest/installation/).
No alternative D1 dependency image or source-refresh shortcut was used.

The repaired fresh layer installed the complete frozen backend dependency set;
the final clean-commit build reused that valid layer and exported the labeled
image. The web image ran `npm ci` and `npm run build` from its pinned Node image
and copied only compiled assets into pinned nginx. OS package repositories still
resolve their current packages: this establishes frozen Python/npm dependencies
and pinned bases, not byte-for-byte rebuild reproducibility of all apt/apk inputs.

Exact final build commands from the repository root:

```sh
docker buildx build --builder hermione-m4-d3-20261115 --platform linux/arm64 \
  --progress plain --load --tag hermione-m4-release-backend:a73c0ae \
  --build-arg HERMIONE_REVISION=a73c0ae0d02fae72dfd40cbb4fbfb1e76b5f4dc8 \
  --build-arg HERMIONE_VERSION=v0.1.0-rc.1 \
  --metadata-file /tmp/hermione-m4-d3-20261115/backend-final-metadata.json .
docker buildx build --builder hermione-m4-d3-20261115 --platform linux/arm64 \
  --progress plain --load --file web/Dockerfile --tag hermione-m4-release-web:c74d8f6 \
  --build-arg HERMIONE_REVISION=c74d8f69448e2487e5168c915f515f81a7c930ef \
  --build-arg HERMIONE_VERSION=v0.1.0-rc.1 \
  --metadata-file /tmp/hermione-m4-d3-20261115/web-corrected-metadata.json .
```

Inputs:

| File | SHA-256 |
| --- | --- |
| Dockerfile | `1a56551c7bf437602f1ce0fd5be81fbcae462606b81f6f367172e3f322bbe4c6` |
| web/Dockerfile | `2bb3926a2b0201e4dcf79f181a4f3b453fbead39969f25ac4ac49e78d9aa0dae` |
| pyproject.toml | `3e2164732df78f370f3473abecf7b58139fed138ca6ec811490b80c2a977490c` |
| uv.lock | `42f259524597ba23909973b172bf00e2cb7fa77a13628cb5f16b1eb5e601af90` |
| web/package-lock.json | `85fbd34c4570d549c58dcdaaf82aea3824718c3436ac0212acc47665fa528b05` |

## Runtime and bounded verification

Network-disabled final-backend probes, capped at two CPUs with
`OMP_NUM_THREADS=2` and `OPENBLAS_NUM_THREADS=2`, passed native imports, Fernet
round-trip encryption, CPU tensor operations, and OpenCV color conversion.
Imports included torchvision, psycopg, Docling's DocumentConverter, API app,
worker and migration entrypoints. Versions: cryptography 48.0.0, torch
2.12.0+cpu, torchvision 0.27.0+cpu, OpenCV 4.13.0.92, Docling 2.95.0 and
psycopg-binary 3.3.4. Architecture was aarch64. No parser/model assets were
downloaded or inference performed by this worker.

The full bundle fixture passed against the frozen backend and original full
pinned web image `hermione-m4-release-web:a73c0ae` (ID
`sha256:258fd48ac7ab8a8c312ef57acc665b9d6514e5f51e8f7004bb5057affe52ba3f`).
It used project `hermione-bundle-1794735601-1529`, an explicitly named
`hermione_bundle_test` database, unpublished Postgres and dynamic loopback HTTP
ports. It verified fresh/repeated actual migrations, source-free setup/key
preservation, D2 liveness/readiness using local model catalogs, separate-worker
credential decryption, nginx SPA serving, database/key/cache-marker restart
persistence, migration exit-73 application-stop ordering and recovery. Its own
containers/volumes/private files were removed; unrelated resources were untouched.
The final corrected web image additionally passed a direct nginx config and
dynamic loopback HTTP/SPA check, and confirmed no node/npm or diagnostic
sourcemaps in its static payload. Its disposable container was removed.

```sh
HERMIONE_BUNDLE_TEST_BACKEND=hermione-m4-release-backend:a73c0ae \
HERMIONE_BUNDLE_TEST_WEB=hermione-m4-release-web:a73c0ae deploy/verify-bundle.sh
python3 deploy/test-publication-policy.py
deploy/verify-cold-install.sh
actionlint .github/workflows/server-images.yml
shellcheck deploy/hermione deploy/verify-bundle.sh deploy/verify-cold-install.sh
sh -n deploy/hermione deploy/verify-bundle.sh deploy/verify-cold-install.sh
```

Eight offline policy regression tests, cold-install verification, actionlint,
shellcheck, shell syntax, Python compilation and `git diff --check` passed.
The frontend lock change justified running all 198 existing web tests (42 files)
with `npm test -- --maxWorkers=2`; all passed. Web lint passed with zero errors
and two existing React Hook warnings. The frozen Docker web production build
includes its TypeScript check and icon derivation. A host `npm run build`
initially lacked Python Pillow; the pinned Docker build supplies it and passes.
No API suites, live source calls, paid models, restore scripts or shared database
resets were run by this worker.

## Frontend advisory triage and compatible remediation

The original pinned `npm ci` reported 22 findings: 3 critical, 7 high,
11 moderate and 1 low. `npm audit --omit=dev --package-lock-only --json` reported
6 findings: 1 critical, 4 high and 1 low. Omit-dev describes npm's dependency
classification, not the emitted browser graph: Vite is also a Tailwind peer.

With coordinator authorization, the targeted command was:

```sh
cd web
npm update --package-lock-only seroval postcss nanoid source-map-js vite
npm ci
npm test -- --maxWorkers=2
npm run lint
npm audit --omit=dev --package-lock-only --json
npm audit --package-lock-only --json
```

No package.json range or framework/UI code changed. Compatible resolved updates:
seroval 1.5.4 → 1.8.1; PostCSS 8.5.15 → 8.5.33; nanoid 3.3.12 → 3.3.20;
source-map-js 1.2.1 → 1.2.2; Vite 8.0.16 → 8.3.8; nested test Vite 7.3.5 →
7.3.8, plus the compiler/platform dependencies required by Vite. Upstream
[Vite release](https://github.com/vitejs/vite/releases/tag/v8.3.8) and
[PostCSS release](https://github.com/postcss/postcss/releases/tag/8.5.33) document
the selected compatible lines. No broad `audit fix --force`, major migration or
advisory suppression was used.

The corrected omit-dev audit reports **one low esbuild finding, zero
high/critical**. The full audit retains **17 findings: 2 critical, 3 high,
11 moderate, 1 low**. There is no security-clean or zero-audit claim.

Both old-lock and corrected-lock `vite build --sourcemap` runs emitted 431 source
modules, including router-core, but **zero seroval, PostCSS, nanoid,
source-map-js, Vite-runtime, esbuild, Vitest or tinypool modules**. This establishes
absence from those generated browser module graphs; it is not a general claim
about future features. The repository has no seroval/fromJSON hydration calls or
SSR path. Final nginx contains only compiled static assets, no Node/npm/test
runner and no diagnostic sourcemaps. The low esbuild Windows dev-server path is
not executed by the nginx server or production Vite8 build; old test Vite7 retains
that tool. Dev/test advisories remain explicit follow-up work; coordinator kept a
Vitest major migration outside this bounded release-build task.

Exact original omit-dev findings and dependency paths:

| Package/path | Advisory references |
| --- | --- |
| Vite7 (Vitest/vite-node) → esbuild 0.27.7 | [GHSA-g7r4-m6w7-qqqr](https://github.com/advisories/GHSA-g7r4-m6w7-qqqr) |
| Vite8 and nested Vite7 → PostCSS → nanoid 3.3.12 | [GHSA-28wg-ghj8-5hjv](https://github.com/advisories/GHSA-28wg-ghj8-5hjv), [GHSA-2v37-7h3g-55p8](https://github.com/advisories/GHSA-2v37-7h3g-55p8) |
| Vite8 and nested Vite7 → PostCSS 8.5.15 | [GHSA-fxqj-rqcc-2cmp](https://github.com/advisories/GHSA-fxqj-rqcc-2cmp), [GHSA-r28c-9q8g-f849](https://github.com/advisories/GHSA-r28c-9q8g-f849) |
| @tanstack/react-router → @tanstack/router-core → seroval 1.5.4 (also seroval-plugins) | [GHSA-p6vx-979v-rg4c](https://github.com/advisories/GHSA-p6vx-979v-rg4c), [GHSA-jp82-f5mq-hwhp](https://github.com/advisories/GHSA-jp82-f5mq-hwhp), [GHSA-97r2-qh9m-474h](https://github.com/advisories/GHSA-97r2-qh9m-474h), [GHSA-wp97-x4hv-qvhp](https://github.com/advisories/GHSA-wp97-x4hv-qvhp), [GHSA-7rv5-mrxv-xcr9](https://github.com/advisories/GHSA-7rv5-mrxv-xcr9) |
| PostCSS and @tailwindcss/vite → @tailwindcss/node → source-map-js 1.2.1 | [GHSA-68fv-2mgg-jv7q](https://github.com/advisories/GHSA-68fv-2mgg-jv7q) |
| Direct Vite8.0.16 / Tailwind peer; Vitest and vite-node → Vite7.3.5 | [GHSA-698v-4r3x-3vcv](https://github.com/advisories/GHSA-698v-4r3x-3vcv), [GHSA-r825-w8mm-5pxw](https://github.com/advisories/GHSA-r825-w8mm-5pxw), [GHSA-587h-7wmj-h5pm](https://github.com/advisories/GHSA-587h-7wmj-h5pm), [GHSA-9jrq-w75r-8gcw](https://github.com/advisories/GHSA-9jrq-w75r-8gcw), [GHSA-rq7h-c2jc-7f22](https://github.com/advisories/GHSA-rq7h-c2jc-7f22) |

Retained dev/test critical paths are Vitest 3.2.6 → tinypool 1.1.1
([worker-options gadget](https://github.com/tinylibs/tinypool/security/advisories/GHSA-5gmw-xhrv-c9v3),
[run-options gadget](https://github.com/tinylibs/tinypool/security/advisories/GHSA-85c8-ppgw-ccpr))
and Vitest → @vitest/mocker 3.x
([redirect traversal](https://github.com/vitest-dev/vitest/security/advisories/GHSA-82fw-gwwq-j7x9),
[manual-mock registration](https://github.com/vitest-dev/vitest/security/advisories/GHSA-qxg6-89mg-rqv8)).
The audit also retains build/test dependency findings for TypeScript-ESLint,
ESLint/config-array, minimatch, brace-expansion, browser mapping/browserslist,
and zod; see the retained full JSON for precise chains. None of the critical
worker/mocker modules appear in the emitted 431-source static graph. No Vitest
server is started during image builds or publication; the workflow runs the
production build, Python policy tests and bundle cold-install checks.

## Parser/tokenizer cache coordination

The acceptance peer independently reported 575,283,366 parser bytes and 698,882
bytes across six default all-MiniLM tokenizer/config files at revision
`1110a243fdf4706b3f48f1d95db1a4f5529b4d41`. Its offline full-backend PDF
normalize plus HybridChunker probe passed with `DOCLING_ARTIFACTS_PATH` selecting
`/var/cache/hermione/docling/models` and default OCR/layout/table options.
Those downloads and inference acceptance belong to the acceptance worker's
record, not this worker's runtime evidence. No additional assets were downloaded
here. The release guide now lists the six files, cache reference, artifact path,
and a time-bounded explicit file-filtered provisioning recipe; the existing
`download-parser-models` command alone does not warm the chunker tokenizer.

## Publication policy and remote work remaining

Compared with the original D3 preparation, the workflow now hardcodes personal
package names, verifies the requesting repository/actor/owner and exact reviewed
source SHA, requires the API to report a private personal repository, checks
existing package privacy before pushes, rejects already-used candidate version
tags across architecture suffixes, and verifies private visibility plus emitted
digest/tag afterward. Successful fully paginated metadata reads are required:
401/403/404 failures never mean a package is absent. Serialized workflow jobs
prevent concurrent workflow publication; external visibility edits or other
publishers must also be excluded. A partial failure can leave one image pushed;
choose a fresh version rather than overwriting the partial candidate.

Official GitHub references establish
[new package private defaults and job-token publication](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry),
[package metadata APIs and access scopes](https://docs.github.com/en/rest/packages/packages),
and [private environment/reviewer plan limitations](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments).
The old environment-reviewer prerequisite is removed: it cannot be enforced on
this private personal repo on Free/Pro/Team. Manual owner-operated publication
instead requires repository variable `HERMIONE_PUBLICATION_ENABLED=true`,
`publish=true`, an exact reviewed `source_revision` matching the workflow SHA,
and the selected candidate version. Tags only build; no main push publishes.
The arm64-only selector and packaging also reject other architectures.

The coordinator reported no repository variables/environments and a personal
admin OAuth login with repo/workflow but no package scopes. No remote mutation
was attempted here. The coordinator must set the explicit variable and dispatch
the reviewed workflow, permit contents:read/packages:write for its GITHUB_TOKEN,
and grant repository Actions access to any existing packages. Actual job-token
access to the user package listing is unverified: an access error is a blocker
to resolve, never a reason to remove checks. Actual existing package privacy,
private pulls, candidate collision availability, registry manifest/attestation
verification and publication are still unverified. Private pull accounts need
read:packages credentials in their Docker credential store; none were logged.
Initial candidate remains v0.1.0-rc.1 only if preflight proves it unused.

No published release, separate-host SSH/client, parser throughput or broader
engine/hardware support claim follows from the local full-image checks. The
acceptance worker owns real note/URL/PDF ingestion and cited retrieval evidence;
the coordinator owns all remote publication and final release decisions.

Local raw build, metadata, audit and fixture logs are retained at
`/tmp/hermione-m4-d3-20261115/`; this committed record preserves the material
commands/results without secrets. `backend-build.log` is the genuine initial
Cargo failure; `backend-build-wheel.log` is the actual repaired frozen install;
`backend-final-build.log` is the clean committed labeled backend export;
`web-corrected-build.log` is the final corrected-lock web build.


## Follow-up: policy preflight before cold image builds

A bounded workflow-only follow-up moves common release-request, syntax, offline
policy and cold-install validation into an always-instantiated five-minute
`validate` job. Its token is scoped to `contents:read` and `packages:read`; only
a manual `publish=true` request executes the GitHub publication-policy helper.
The helper still requires the exact personal repository/owner/actor, private
repository/packages, reviewed SHA, opt-in and unused version. Access failure
stops the dependency chain before any image build or registry push. The early
JSON evidence is uploaded separately even on helper failure when available.

`build` now requires successful `validate`; manual dry-build and tag events run
that job successfully without any package API call, so there is no skipped-job
dependency trap. The existing write-capable publishing job retains a full
preflight directly before the backend publishing action and its separate web
preflight; early validation never substitutes for the final collision/privacy
rechecks. No workflow-level permission was expanded, no reviewer/environment
gate was added, and no engine, image, application or dependency input changed.

GitHub documents [job dependencies](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idneeds)
and [job-level token permissions](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idpermissions).
Validation: actionlint, all eight offline policy regressions, cold-install
verification and diff whitespace checks passed. Images were not rebuilt for
this workflow/docs-only change; prior source labels remain accurate. Actual
GITHUB_TOKEN package-list access is still for the coordinator to discover with
the reviewed remote run, and the user explicitly deferred local GHCR login
until local checks finish. No remote action or credential change occurred here.

## Remote run 43702149209: early metadata failure, no publication

The coordinator dispatched the reviewed personal/private workflow at exact main
SHA `cd26a1b9fcd8101efb45a479d8eb45543e7ad701`, with the repository publication
variable enabled and manual candidate `v0.1.0-rc.1`, platform linux/arm64 and
`publish=true`. Read-only monitoring independently verified that head SHA and
`workflow_dispatch` event on
[run 43702149209](https://github.com/sharatvisweswara/hermione/actions/runs/43702149209).
The run was created at 2026-11-15 10:02:48 UTC, started validation at 10:02:53,
and settled **failure** at 10:03:02; there was no prolonged queue or stalled step.

| Job | ID | Result |
| --- | --- | --- |
| validate | 132775400105 | Failed at `Preflight personal private publication before image builds` |
| build | 132775447243 | Skipped |
| publish | 132775447416 | Skipped |

The common request, offline policy, syntax and cold-install checks passed.
At 10:02:57 UTC the first package-list request failed with exactly:

```text
GitHub metadata request failed: HTTP 400 (users/sharatvisweswara/packages?package_type=container&per_page=100&page=1)
```

The job's setup log explicitly recorded token permissions `Contents: read`,
`Metadata: read` and `Packages: read`. Code ordering places this failure after
request owner/actor/opt-in/version/source and private-personal-repository checks;
it does not establish successful package visibility or candidate collision
verification. HTTP 400 was treated as a hard failure. No build, image push,
manifest, publication attestation, post-push privacy check, or install artifact
was produced by this run; pre-existing candidate/package state is unknown.

The early evidence upload succeeded:

| Evidence | Value |
| --- | --- |
| Artifact | `hermione-v0.1.0-rc.1-arm64-preflight` |
| Artifact ID | `14156812634` |
| API-reported archive size | 300 bytes |
| API-reported archive digest | `sha256:a929d789bf798a8dd4bc4513a91e8e7f5617b93a4c166871c24d07096bcfce43` |
| Created / expires | 2026-11-15 10:02:58 UTC / 2026-12-15 10:02:58 UTC |
| Extracted JSON SHA-256 | `de15e8bdbf6fb0bf7359c97f9cc051b67acc860f7936b521dee858f1e429bfbd` |

Its `privacy-early-preflight.json` contains `passed: false` and the exact HTTP
400 error above. Monitoring used `gh run view` and `gh run download` with
`--repo sharatvisweswara/hermione`, plus read-only Actions job/artifact API paths
explicitly under `repos/sharatvisweswara/hermione`. Sanitized failure and
permission excerpts were inspected without outputting credentials or complete
environments. Raw GitHub-masked logs and the extracted artifact remain locally
under `/tmp/hermione-m4-d3-20261115/run-43702149209/`.

### Diagnosis boundary and approved bounded diagnostics

The [official package endpoint documentation](https://docs.github.com/en/rest/packages/packages#list-packages-for-a-user)
accepts this URI, `package_type=container`, and the first-page parameters;
100 × 1 is below its documented 10,000 pagination bound. It also lists GitHub
App installation tokens as supported. GitHub documents the
[repository-scoped installation nature of GITHUB_TOKEN](https://docs.github.com/en/actions/concepts/security/github_token).
The coordinator's separate personal OAuth reproduction received a 403 with a
missing `read:packages` message; that is a different token and response from
this job's 400. Neither that response nor HTTP 400 alone proves the job token
was unsupported. No malformed-path or pagination implementation defect was
identified.

The original helper deliberately discarded the error response body, so its
artifact cannot recover GitHub's specific 400 reason. A fully offline
reproduction of the original helper produced the exact same failure artifact
and confirmed the documented GET URI and absence of retries; supplying a
synthetic detailed server reason also proved that the original helper omitted
it. Authentication/access versus another server rejection therefore remains
unresolved, rather than being presented as a confirmed token-type diagnosis.

After reviewing a concrete local proposal, the coordinator authorized a narrow
amendment to `deploy/verify-publication.py`:

- Only the exact failed personal listing URI above can supply extra diagnostics;
  other endpoints' error bodies are not read.
- Read at most 4,097 bytes and omit the diagnostic if the body exceeds 4,096.
  Decode only the standard top-level JSON string `message`; ignore every other
  field, headers, malformed JSON, wrong value types and diagnostic read errors.
- Mask the actual GH_TOKEN, recognizable GitHub token prefixes, and Bearer/Basic
  authentication values before truncation. Emit only a printable single ASCII
  line capped at 512 characters, appended to the existing HTTP status/path.
- Every HTTP error still raises `PolicyError`, including 400/403/404; there is
  no absence fallback, retry, token-scope change or alternate namespace/endpoint.

Six meaningful offline regressions were added beside the original eight tests,
covering message-only selection, redaction before truncation, control removal,
4,096/4,097-byte and malformed/read-failure boundaries, exact-path restriction,
and API-level fail-closed/no-retry behavior for 400/403/404. All **14** tests
passed, as did Ruff for both changed Python files, Python compilation,
actionlint and `git diff --check`. Import/line/context-manager formatting in
those two owned files was corrected for the same Ruff check. The workflow
already runs this test file, so the extra checks need no workflow change.

This amendment improves observability; it does not fix or waive the unresolved
400 response. No further workflow was run or approved, no resource was mutated
remotely, and no build/inference or image rebuild was performed during monitoring.
The coordinator will review/merge the diagnostic commit and may dispatch one
fresh early preflight at a new exact reviewed SHA to obtain the safe server
reason before deciding credential requirements. Private publication, manifest/
privacy/attestation verification, registry pulls, actual desktop/remote-client
and released-version upgrade gates remain open. Mac Docker GHCR login remains
unconfigured and explicitly deferred; no login or credential action was taken.

## Second remote run 43702888949 and one-shot request comparison

Read-only inspection confirmed
[run 43702888949](https://github.com/sharatvisweswara/hermione/actions/runs/43702888949)
was a manual dispatch at reviewed SHA
`c1bf72d8eff26f62f727a152cc5548d124c4f557`. It was created at
2026-11-15 10:11:47 UTC and completed **failure** at 10:12:00. Validation job
`132777651400` failed at the early personal-package preflight; common checks and
the evidence upload passed. Build `132777699928` and publish `132777700097` were
skipped, so this run also produced no image, manifest, publication attestation
or install artifact.

The bounded diagnostic amendment recovered only this standard message:

```text
GitHub metadata request failed: HTTP 400 (users/sharatvisweswara/packages?package_type=container&per_page=100&page=1); GitHub message: Invalid argument.
```

Retained artifact `hermione-v0.1.0-rc.1-arm64-preflight`, ID `14157178000`, is
322 bytes with API-reported archive digest
`sha256:bf81f649085cd10ad153d378c8b4dcc688a66d5cf04f877a2205b76afe1e0bea`,
expiring 2026-12-15 10:11:56 UTC. The extracted JSON SHA-256 is
`9228cab4823ff189d6eace07298a345c5e68db72eb89de95e9f24aaf3f27df48`.
It records `passed: false` and the exact error above. Local evidence remains at
`/tmp/hermione-m4-d3-20261115/run-43702888949/`. No authentication conclusion is
established by the generic message, and HTTP 400 still means a hard blocker.

### Prepared standalone diagnostic, not yet run remotely

The coordinator requested one bounded comparison before deciding credential
requirements. `.github/workflows/package-access-diagnostics.yml` contains only a
manual-dispatch, five-minute diagnostic job with `contents:read` and
`packages:read`. Workflow and probe both require personal owner/actor and exact
`sharatvisweswara/hermione`; the probe also checks the reviewed 40-character SHA
matches GITHUB_SHA and confirms the repository API reports private personal User
ownership. No arbitrary URL, owner, package, API version or token input exists.

After that fixed repository identity GET, `deploy/probe-package-access.py` makes
each of these six GETs exactly once:

| Probe label | Fixed path | API version |
| --- | --- | --- |
| user-defaults | `users/sharatvisweswara/packages?package_type=container` | 2022-11-28 |
| user-page30 | `users/sharatvisweswara/packages?package_type=container&per_page=30&page=1` | 2022-11-28 |
| user-page100 | `users/sharatvisweswara/packages?package_type=container&per_page=100&page=1` | 2022-11-28 |
| user-page100-new-api | Same original page100 path | 2026-03-10 |
| selected-backend | `users/sharatvisweswara/packages/container/hermione-backend` | 2022-11-28 |
| authenticated-user-defaults | `user/packages?package_type=container` | 2022-11-28 |

GitHub documents the [user-list/direct-package and authenticated-user-list paths](https://docs.github.com/en/rest/packages/packages).
Its [API version table](https://docs.github.com/en/rest/about-the-rest-api/api-versions)
currently lists 2026-03-10 as newest and 2022-11-28 as supported through
2028-03-10. Thus the comparison tests the request shape/version hypothesis rather
than assuming an obsolete-version cause. The `/user/packages` request is a
separate documented observation, never a fallback in the publication workflow.
No organization/work-namespace endpoint is used.

The probe disables redirects, fixes its origin to HTTPS api.github.com, allows
only the six path/version pairs plus the one repository guard, and uses GET only
with 15-second request timeouts and no retries. Error JSON reads are capped at
4,096 bytes (one extra byte detects oversize), success reads at 1 MiB. Only the
standard string `message` is emitted on error: actual token, GitHub token prefixes
and Bearer/Basic values are redacted before a printable single-line ASCII
512-character cap. No headers, raw bodies, unrelated fields or exception details
are logged.

On HTTP 200 the probe emits only returned-page item count and metadata for the
two fixed Hermione package names: verified personal ownership, visibility and
nonnegative version count when available. Unrelated package names never enter
the report. Wrong-owner/non-private selected data and invalid JSON shapes fail
validation. HTTP errors, transport failures and direct 404s retain failure
status; all six observations are collected once and the process exits nonzero
on any failed observation. Empty single-page lists do not become absence claims,
complete inventory claims or publication permission. Every report is explicitly
diagnostic-only and the workflow has no build, login, push, publication or
production-policy-edit step. Its sanitized JSON is retained as a separate
30-day Actions artifact even if a comparison fails.

Ten new offline tests cover owner/source/repository guard ordering, all six
requests exactly once, fail-closed 400/403/404/transport results, unrelated-name
filtering, private metadata, invalid response shapes, path/version allowlisting,
GET/timeouts/no redirects, read bounds and redaction. All ten and the existing
14 publication regressions pass; Ruff, Python compilation, actionlint for both
workflows and `git diff --check` also pass. Existing publication guards and
workflow behavior are unchanged. No diagnostic job was dispatched, no remote
resource/credential was changed and no images or inference were run here.

If every valid job-token comparison fails, access to a personal metadata
credential with `read:packages` becomes a real user gate. Options are to provide
a separately authorized personal classic read-only package PAT through a secret
in the personal repository for a future reviewed metadata-only integration, or
to retain local images and defer publication until access is available. Registry
publishing can retain GITHUB_TOKEN; none of these options justify removing live
owner/private/version checks. No credential input/fallback has been implemented,
no Docker credentials may be extracted/reused, and no secret should be requested
in chat. The coordinator alone owns the one reviewed diagnostic dispatch and any
later credential decision; private pulls, desktop/client and released-upgrade
gates remain separate and open.

## Observed one-shot diagnostic 43703655330 and optional credential split

Read-only inspection and the retained artifact independently confirmed
[run 43703655330](https://github.com/sharatvisweswara/hermione/actions/runs/43703655330)
at reviewed SHA `d3e32c29483e0b4e068bfce7c08001ac1ceb7a29`. It was created at
2026-11-15 10:21:08 UTC and completed failure at 10:21:28. Diagnostic job
`132779985649` passed its offline checks and private-personal/source guard
(`guard_passed: true`), collected the complete fixed comparison and exited
nonzero. Artifact upload succeeded. No build/publish job exists in this workflow.

| Exact observation | API version | HTTP | Bounded standard message |
| --- | --- | --- | --- |
| Personal user container list, default pagination | 2022-11-28 | 400 | Invalid argument. |
| Same personal list, per_page=30 and page=1 | 2022-11-28 | 400 | Invalid argument. |
| Same personal list, per_page=100 and page=1 | 2022-11-28 | 400 | Invalid argument. |
| Same original page100 list | 2026-03-10 | 400 | Invalid argument. |
| Direct personal hermione-backend metadata | 2022-11-28 | 404 | Package not found. |
| Authenticated-user container list, default pagination | 2022-11-28 | 400 | Invalid argument. |

The comparison found no successful namespace-list request shape or API-version
variant in **this run**. Its direct 404 is not proof of absence, and these
observations do not establish categorical GitHub behavior for every token or
repository. No private package metadata, collision availability, image manifest,
publication attestation or registry-pull success was established.

Artifact `hermione-personal-package-access-diagnostics`, ID `14157650954`, is
450 bytes with API-reported archive digest
`sha256:c44bf0070d76d90ff47cd4a9e76220a0c737f149adf07320caf4d2e3b506f045`,
expiring 2026-12-15 10:21:23 UTC. Extracted JSON SHA-256 is
`68142da46e1be2d8987f7e4065c4659f563f357d69b4540708ba5666153bc0cd`; it is retained under
`/tmp/hermione-m4-d3-20261115/run-43703655330/artifact/`. No further endpoint
investigation or remote diagnostic/publication run was performed by this worker.

### Prepared optional read-only metadata credential

The coordinator authorized `HERMIONE_PACKAGE_READ_TOKEN` support, not secret
creation or use of broader scopes. GH_TOKEN remains GITHUB_TOKEN in every
workflow Python step and remains required for private repository identity/
contents checks. Registry login and image publication still use GITHUB_TOKEN.
Only the five production Python pre/post metadata steps and the one standalone
Python probe step receive the optional secret as a step environment value;
build, registry-login, checkout and artifact actions receive no such input/env.

In `verify-publication.py`, the read credential is selected only for exact
personal container list/direct-package/version-list GET routes already used:
`hermione-backend` or `hermione-web`, with bounded existing page100/page1–100
pagination. Repository, other-owner/host, unrelated package, version-ID/write
routes and unexpected query variants cannot select that credential. Every
request explicitly uses GET; redirects are disabled to prevent forwarding a
credential to another URL. Missing GH_TOKEN still fails even if a read secret
exists. Missing/empty optional secret uses the existing job token; any access
error remains a PolicyError, with no automatic alternate-token retry, absence
assumption or weakening of owner/private/source/version/collision checks.

The manual diagnostic retains its original fixed allowlist. Its optional read
credential can be selected only for those six package path/version pairs,
including the documented authenticated-user list; the repository guard always
uses the job token. Reports label `personal-read-secret` versus `job-token`
without values. Errors redact **both** known credentials (longest first), token
prefixes and auth values before the existing printable single-line cap. Raw
headers/bodies/credentials are not emitted. Success metadata still filters all
unrelated names and verifies selected personal ownership/privacy.

Ten additional offline split-credential regressions cover allowed metadata and
version routes, exclusion of other endpoints/owners/hosts/write paths, absent
optional credentials, required job identity, both-credential redaction, no
auth-retry fallback and redirect denial, plus the diagnostic's separate routing
and credential-mode output. All **34** offline checks pass (20 publication and
14 standalone diagnostic), as do Ruff for the four helpers/tests, Python
compilation, actionlint for both workflows and `git diff --check`. No image or
application/runtime input changed, so no rebuild/inference or broad application
suite was run.

Concrete remaining human action, after coordinator review, is a personal classic
PAT with **read:packages only** entered directly at the interactive prompts of:

```sh
gh secret set HERMIONE_PACKAGE_READ_TOKEN --repo sharatvisweswara/hermione
docker login ghcr.io -u sharatvisweswara
```

No broad repo, package-write or package-delete scope is required on that PAT;
GitHub CLI's existing administrative authorization to set the secret and
GITHUB_TOKEN's repository/publication permissions remain separate. The value
must never be sent in chat or extracted from existing Docker config/auth. The
release guide links official package-authentication, GitHub CLI secret and Docker
login documentation. This worker created no secret, performed no login, changed
no scope/settings, ran no remote retry and pushed nothing. The optional path is
reviewable code only; successful read-token metadata access, private publication,
private registry pulls, desktop/client and released-upgrade gates remain open.
