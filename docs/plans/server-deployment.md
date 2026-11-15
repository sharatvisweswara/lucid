# Server deployment and operation

## Outcome and scope

Milestone 6 makes a private, single-user Hermione server straightforward to
install, connect to, diagnose, back up, and upgrade. Keep Python, FastAPI,
Procrastinate, Postgres/pgvector, Docling, and independent clients. Docker
Compose remains the deployment baseline. The native/embedded monolith is
deferred by product decision on 2026-11-14.

The first supported shape is one operator-controlled server with persistent
storage and a configured model endpoint. A separate Mac client is supported;
the client never owns server startup. On 2026-11-15 the user selected the current
Apple M4 Mac as the first server target, using `linux/arm64` containers. Keep a
CPU-compatible image and host-managed local model endpoint. Do not advertise
amd64 or accelerator-specific images without their own acceptance checks.
The observed runtime is Podman Engine 6.0.2 in a Fedora 44 arm64 VM, driven by
Docker CLI 28.1.1/Compose 2.35.1. No Docker Desktop or other-engine acceptance
is implied, and the configured engine was not changed.

Use private GHCR packages in personal `SharatVisweswara` (canonical login
`sharatvisweswara`), with repository `sharatvisweswara/hermione`. Every GitHub
resource for this app stays in the personal namespace; never use the work
organization. Verify owner and package privacy before publication, and ask if
the destination is unclear. The initial release candidate is `v0.1.0-rc.1`,
unless that version already exists; never overwrite an existing published tag.

There are zero existing users and no data to migrate. Correct configuration
conventions directly; do not build a legacy data migrator or dual runtime.
Once real data is stored, upgrades and restore must preserve it.

## Current implementation and gaps

The existing Compose file already separates Postgres, migrations, API, worker,
and optional static web client. The migration service orders startup, and
frontend clients select an origin through `/api/bootstrap`.

D1 now supplies the current operator environment inventory, shared private key
provisioning, backend env injection, explicit model endpoints, structural startup
validation, and bounded optional model checks. It is implemented in `fa5f714`
and merged in `4540983`; fresh container and restart verification is recorded in
[the configuration evidence](../history/server-configuration-2026-11-14.md).

D2 now provides independent liveness/readiness and remote CLI diagnostics in
`494c5e1`; see [the diagnostics guide](../guides/server-diagnostics.md).
Versioned release images, authenticated remote access, parser/model cache policy,
backup/restore and upgrades still need the supported contracts below. MCP
currently requires direct backend/database access.

The saved-origin startup/reload failure in
[the reconciliation record](../history/roadmap-reconciliation-2026-11-14.md) was
repaired in `b829fd2`. All five existing browser workflows now pass; broader
manual onboarding acceptance remains open.

## Task order and acceptance

### D0 Repair saved endpoint startup and reload — complete

Owner: [onboarding completion](onboarding-completion.md). Completed in `b829fd2`.
Three new StrictMode tests reproduced the failure before the fix. Verification:
35 focused connection tests, 198 total web tests, all five existing browser
workflows, web lint, and production build passed. The acceptance contract below
is retained for regression coverage.

- Reproduce the saved-origin lifecycle under the real app's React StrictMode.
  Inspect the startup effect's `startupChecked` guard and cancellation path;
  confirm the cause before changing it.
- Add a meaningful regression test for effect cleanup/restart and a stored
  endpoint. Preserve bounded probes, failure states, endpoint isolation, and
  retry/edit recovery. Do not disable StrictMode or skip browser tests.
- Acceptance: `task e2e` passes all five existing workflows, saved-origin
  reload reaches the app, and an unavailable/incompatible server still reaches
  an actionable error. Run focused runtime tests and the web build.

### D1 Make server configuration repeatable — complete

Completed in `fa5f714`, merged in `4540983`. Verification: 209 focused
regressions; fresh separate API/worker credential use; repeated setup/restart;
invalid/conflicting keys; missing/unreachable model diagnostics; absent-file
bootstrap; and host-owned mode 0600 provisioning. The tested backend image is
linux/arm64, not a cross-platform release claim. Combined main verification
passed 516 backend tests (2 skipped) and all five browser workflows.

- Define one operator-facing configuration inventory matching
  `src/hermione/config.py`; correct `.env.example`, model defaults, and guide
  examples. Decide which values are required, optional, and sensitive.
- Reuse or extend the existing `hermione secrets ensure-key` path to provision
  one persistent key. Preserve an existing key on repeated setup; never
  regenerate it on container startup or disclose it in diagnostics.
- Wire the same key into API and worker, with Slack OAuth configuration where
  required. Keep passwords/tokens in backend secret storage and out of web
  assets. Make missing/malformed configuration fail clearly.
- Make the embedding and generation endpoints explicit. Support an endpoint on
  the server/host or another private machine without assuming
  `host.docker.internal` exists on every Docker host. Model downloads must be
  visible and reproducible; no silent cloud fallback.
- Acceptance: from the supported setup path, API can create a credentialed
  connector and a separate worker can decrypt/use it; restart/repeated setup
  retains access. Invalid keys and unreachable/missing models produce useful
  errors without exposing credentials. Verify on a fresh disposable install.

### D2 Expose useful diagnostics and readiness — complete

Completed in `494c5e1`. Verification: 542 backend tests with 2 opt-in skips;
fresh/repeated migrations; real native heartbeat advancement with the default
worker slot busy; stopped, killed/stale and restarted worker; missing models;
unreachable database; CLI success/failure; preserved bootstrap/library access.
Probes are bounded and cached, use independent DB access, and do not gate library
routes. Blocking the worker event loop correctly produces stale readiness.
This is source-level acceptance, not released-image or inference-throughput
acceptance. The original contract follows for regression coverage.

- Keep compatibility bootstrap distinct from liveness and readiness.
- Report database reachability/schema readiness, queue/worker heartbeat,
  required model availability, and per-component errors. Treat optional source
  outages and a disabled decision model separately from a dead backend.
- Keep health requests bounded and usable while extraction or chat is busy.
  Add a concise operator diagnostic command/report and documented log locations.
- Acceptance: stop or misconfigure each dependency in an isolated environment;
  diagnostics identify the failed component and recovery action. A healthy
  bootstrap alone must not mask a stopped worker or missing embedding model.

### D3 Ship a versioned private deployment bundle

Priority: P1; depends on D0–D2 before release acceptance.

**Preparation integrated** in `797cb9b`: digest-based source-free artifacts,
manual/tag-only workflow with publication disabled by default, explicit ordered
migrations, persistent data/key/cache policy, nginx static web runtime and
loopback API/web over authenticated operator SSH. Local arm64 fixture checks
passed actual D2 readiness, credential/restart persistence, SPA serving and
forced migration failure ordering. Cold-install pulling works without an
operator file. See [the release guide](../guides/server-release.md).
Publication, registry visibility/access, target hardware, actual separate-host
SSH and released-artifact note/URL/PDF inference/retrieval remain open. Local
fixture success does not complete D3. Final D4 bundle backup integration passed
in `af0ceaa` after the JSON-valued Settings correction in `7c89b81`: explicit
CORS JSON, private payload checksums, source service resume and worker credential
decryption all passed. No actual image publication or workflow run occurred.

Full pinned builds then passed in `a73c0ae`/`c74d8f6`, correcting a genuine forced
cryptography-source Cargo incompatibility without changing the Python lock.
Compatible frontend lock updates passed all 198 web tests and the coordinator's
five browser workflows. Production audit has no high/critical findings; retained
dev/test advisories are explicitly triaged in [the build evidence](../history/server-m4-release-build-2026-11-15.md),
with no zero-audit claim. Publication now enforces personal/private owner,
repository, reviewed SHA and candidate collision/privacy checks, including a
cheap read-only gate before builds (`01a35b4`).

All 14 local full-image checks passed in `bc7b173`: note/URL/PDF actual host
Ollama inference, 768-dimensional vectors, generated summaries, factual supporting
citations, restart and exact-image source-deleted restore. See
[the acceptance evidence](../history/server-m4-acceptance-2026-11-15.md).
Actual private registry publication, attestations and pulled-digest installation
remain open. User deferred local registry login until after local checks.

Local checks are complete. Publication attempts
[43702149209](https://github.com/sharatvisweswara/hermione/actions/runs/43702149209)
and [43702888949](https://github.com/sharatvisweswara/hermione/actions/runs/43702888949)
stopped at early metadata verification before image builds/pushes. The bounded
read-only [diagnostic](https://github.com/sharatvisweswara/hermione/actions/runs/43703655330)
confirmed HTTP 400 for all five namespace-list variants with the job token;
the selected-package HTTP 404 does not establish absence. No image was published.

`417ec66` supplies an optional personal `HERMIONE_PACKAGE_READ_TOKEN` only to
fixed personal package metadata GETs. Repository identity and publishing retain
the job token; no broader personal repo/write/delete scope is requested. All 34
focused policy/probe checks pass. The secret is absent and neither Docker nor
Podman has a GHCR login. The next human step is to enter a personal classic PAT
with `read:packages` directly into the personal repository secret prompt and
registry login, per [the release guide](../guides/server-release.md). Never send
the token in chat or commit it. Then verify read-only metadata before a fresh
reviewed-SHA publication and private pulled-digest acceptance.

- Publish versioned backend/web images through a repeatable release process;
  select registry and package permissions during implementation. Installation
  should require the deployment bundle/configuration, not compilers, npm, uv,
  a source checkout, or rebuilding Docling on the server.
- Define persistence for Postgres, the encryption key, and parser/model caches.
  Keep migrations an explicit ordered step with a nonzero failure exit; do not
  start API/worker against a failed migration.
- Bind internal database/worker/model services privately by default. Provide
  a supported authenticated access path before exposing a separate server to
  clients; document TLS, browser-origin, SSE/proxy, and credential boundaries.
  This is single-user access, not organizations/RBAC/multiuser account work.
- Make web origin selection work beyond same-machine localhost. Decide the
  model hosting profile explicitly rather than bundling an untested accelerator
  matrix into the first release.
- Acceptance: a clean supported server can install, connect an independent
  client, ingest note/URL/PDF fixtures, retrieve cited results, and recover
  after restart using the released artifacts. Test both advertised image
  architectures; verify private binding and the authenticated client path.

### D4 Verify backup restore and upgrades

Priority: P1; depends on D1 persistence and D3 release artifacts.

**Independent backup/restore baseline verified** in `d25e8be`, with streaming and
early ownership validation in `7d8557a`. The private archive binds the database,
configuration and original encryption key. Restore generates an isolated fresh
topology, validates compatible image IDs and leaves API/worker off after
interrupted-work reconciliation. A source-deleted arm64 roundtrip verified corpus,
hybrid retrieval/citations, separate-worker credential access and pending jobs;
61 utility tests pass after the inert complex-Settings parsing correction in
`7c89b81`. See [the guide](../guides/backup-restore.md) and
[evidence](../history/server-backup-restore-2026-11-14.md). D4 remains open for
released-version upgrade, actual migration-failure recovery and serving cutover;
a failed pg_restore cleanup test does not satisfy those acceptance checks.

The full-build source-deleted restore additionally passed in `bc7b173`, retaining
actual inference-derived corpus/vector/summary/canonical fingerprints and
separate-worker credentials. Internal-only restored retrieval replayed an actual
source query vector; it does not claim fresh restored inference. Versioned upgrade
and genuine Alembic failure recovery remain open.

- Back up database state and the encryption key together with required
  configuration; distinguish optional rebuildable caches. Define how a backup
  treats running jobs and an interrupted chat turn.
- Restore into an isolated fresh server. Verify documents, summaries,
  retrieval/citations, connector decryption, and queue reconciliation.
- Document release selection, migration, failure recovery, and downgrade
  boundaries. Restore a compatible backup when schema changes are irreversible;
  do not advertise blind Alembic downgrade as a universal rollback.
- Acceptance: restore succeeds without the original host; one versioned
  upgrade and a simulated migration failure preserve recoverability. Stop/start
  and ordinary updates never delete library volumes or rotate the key.

### D5 Make MCP usable with a separate server

Priority: P1; can be shaped during D2, ships after the access boundary in D3.

**First path selected:** authenticated SSH stdio into the existing backend API
container, retaining all 18 current tools. The audit in `82b8467` found this
smaller than an API mount plus a separately packaged client relay for the current
single-operator deployment. See [the architecture scope](../architecture/remote-mcp.md).
Launcher preparation is integrated in `c4a46f7`; 11 isolated checks and a real
local Docker exec probe passed discovery, confirmations, cancellation, EOF and
abrupt-attachment cleanup. Bundle inclusion passed in `9021c94`, preserving exact
launcher bytes, mode 0755 and payload checksums. Actual SSH loss,
authentication, two-client resources, real DB/parser cleanup and desktop-client
acceptance remain open. No local backend or database credentials are required.

Native loopback SSH acceptance subsequently passed in `ec79bb9` on the selected
M4 Mac with the full frozen arm64 backend: strict key failures, two independent
sessions, cancellation, EOF and client/server SSH-kill cleanup, retained API
liveness and reconnect. All 11 transport regressions also pass. See
[the evidence](../history/server-m4-ssh-2026-11-15.md). Temporary unprivileged
sshd/keys were removed; production Remote Login and user SSH/app configuration
were unchanged. A second physical host, actual desktop UIs and real
DB/parser/provider disconnect cleanup still need acceptance.

- Choose a thin HTTP-backed local stdio bridge or a server-hosted MCP transport
  only if SSH stdio fails a measured requirement or the operator access policy
  changes. Preserve the MCP tool contract and reuse backend services; do not
  give desktop clients database credentials.
- Apply the same private access/credential policy as the HTTP API. Specify
  timeouts, reconnect behavior, and how slow ingest/answer work is observed.
- Acceptance: an AI client on another machine can capture/search/retrieve
  evidence without installing the Python backend or reaching Postgres directly.

## Verification and completion

Keep the current deterministic API/worker/web suite as the baseline. Add
deployment checks for behaviors unit tests cannot establish: separate-container
secret access, migrations, clean installation, restart, model connectivity,
backup/restore, authentication, and published image architecture.

Use disposable test databases/volumes for destructive checks. Record exact image
versions, commands, and results in release evidence. Update
`docs/guides/backend-deployment.md`, `dev-setup.md`, `api.md`, and `mcp.md` with
the supported contract as each slice ships. Mark milestone outcomes complete
only after their acceptance criteria pass.

Integration check after D0–D2, S1 screening and the D4 baseline (2026-11-14,
`acb173f`): 586 backend tests passed with 2 opt-in Ollama skips against the
dedicated `hermione_merge_test` database; all five unchanged `task e2e` browser
workflows passed using exclusively reserved `hermione_e2e`. The 21 standalone
evaluation checks also passed after integration. This does not establish D3
released-image, authenticated remote-client or hardware acceptance.

Subsequent integration checks passed all 61 backup utility tests and all 11
standalone MCP launcher/protocol tests. The local bundle backup smoke and Docker
exec teardown probes are recorded in the release and MCP guides; they do not
substitute for a separate-host SSH or released-image acceptance run.

## Non-goals and risks

No native rewrite, SQLite port, Kubernetes, high availability, multiuser
features, public SaaS, source expansion, or mandatory decision-model service.
Do not grow optional accelerator/hosting profiles before the baseline works.

The main risks are publishing images that only work on a development machine,
losing the encryption key, reporting a healthy API with a dead worker, model
downloads/cache growth, and calling a source-code build a supported install.
D1–D4 retire those risks with installation and failure-recovery checks.
