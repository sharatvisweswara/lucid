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
