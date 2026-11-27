> Identity transition: the historical acceptance records and hashes below predate Lucid 0.1.1. They are not checksums or release acceptance claims for renamed artifacts; rebuild and verify the new source before installation.

# Preparing and installing a private server bundle

This is the D3 **preparation** contract. No Lucid images or release tags were
published by this work. The selected first server is the current Apple M4 Mac running linux/arm64
containers; publication is private GHCR under personal sharatvisweswara only.
Remote package permissions and released-artifact acceptance still need verification. The bundle is
for one trusted operator on one trusted server, using an existing private model
endpoint. It contains no Ollama, accelerator stack, application login, or public
reverse proxy. The bundle includes the fixed MCP stdio launcher; its remote
transport/client contract is documented in the
[MCP guide](https://github.com/sharatvisweswara/lucid/blob/c4a46f7bf90165d80412e66851b52771eea7cfd5/docs/guides/mcp.md).

## What is prepared

The source definitions live in `deploy/`; the isolated install artifact contains:

| File | Purpose |
| --- | --- |
| `compose.yaml`, `lucid`, `provision.py` | Separate Postgres, migration, API, worker and static web services; operator lifecycle commands. No source checkout/build contexts. |
| `mcp-stdio.sh` | Unmodified executable D5 launcher beside the configuration/Compose files; starts an MCP process in the already running API container. |
| `release.env` | Version/source revision, selected architecture, immutable backend/web/Postgres image references, stable project name, loopback host ports. Contains no keys. |
| `operator.env.example` | Small private configuration template; setup creates `operator.env` beside it. |
| `configuration-inventory.env.example` | Full backend inventory copied from the source version's `.env.example`. Add optional settings to `operator.env` as needed. |
| `backup_restore.py`, `backup-restore.md` | Unmodified D4 backup/isolated restore baseline; requires host Python 3.11+ without pip packages. |
| `plaid-source.md` | Optional bank-connection settings, account selection and recovery. |
| `server-release.md`, `SHA256SUMS` | This guide and payload integrity checks. |

Backend and web images are separate. The web runtime is nginx serving compiled
assets and SPA routes on container port 4173; it contains no npm, Python backend,
operator env, or connector credentials. The Python dependency lock retains the
CPU-only Linux torch index. GPU compatibility and throughput are not established.

The M4 frozen web build exposed npm advisories. Compatible locked updates remove
all high/critical findings from the omit-dev audit, while one low build-tool
finding and dev/test advisories remain; the final nginx runtime has no Node/npm
or test runner. This is not a zero-audit or security-clean claim. See the
[M4 evidence and dependency triage](../history/server-m4-release-build-2026-11-15.md)
for exact findings, emitted-bundle checks, and the deferred Vitest major migration.

## Before enabling publication

The selected packages are **ghcr.io/sharatvisweswara/lucid-backend** and
**ghcr.io/sharatvisweswara/lucid-web**, associated with the private personal
repository **sharatvisweswara/lucid**. Never use a work organization or public
package. Repository privacy alone does not establish package privacy. GitHub
[documents that newly published container packages default to private](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry#pushing-container-images).
The workflow never changes visibility.

The workflow `.github/workflows/server-images.yml`:

- Runs only on manual dispatch or `v*` tag pushes; tags build without publication
  and merging to main does not publish. Both paths build linux/arm64 on a native
  arm64 runner. amd64 is not an advertised release target.
- Uses frozen uv/npm locks, pinned Python/Node/nginx image indexes, uv 0.13.8,
  Buildx v0.39.0, action commits and BuildKit/SBOM scanner images. The backend
  installs the hash-locked cryptography wheel: forcing its source build with
  Bookworm Cargo fails on Cargo.lock version 4. The Python lock is unchanged.
- Runs a five-minute `validate` job before any image builds. Common request,
  syntax, offline policy and cold-install checks run for manual dry builds and
  tags too. Only a manual `publish=true` request contacts GitHub for the early
  owner/private/source/version/package preflight; its job token has only
  `contents:read` and `packages:read`. Any preflight/access failure prevents the
  dependent build and publication jobs. Early policy evidence is retained as a
  separate Actions artifact, including on failure when the helper wrote it.
- Publishes only after the personal owner explicitly dispatches `publish=true`,
  selects a reviewed ref, supplies its exact 40-character `source_revision` and
  version, and sets repository variable `LUCID_PUBLICATION_ENABLED=true`.
  The helper compares the supplied revision with the workflow SHA and verifies
  the repository API reports a private repository owned by a personal User.
- Hardcodes the two personal package names. Before publication it requires a
  successful fully paginated package listing, rejects non-private or wrong-owner
  existing packages, and rejects any existing candidate version tag, including
  architecture suffixes. Metadata access errors fail closed. It repeats the
  preflight immediately before the backend publish action, then rechecks web
  before its publish action, and serializes workflow publication jobs. The early
  read-only check does not replace these race/collision checks.
- Verifies each published package remains private and its version tag resolves
  to the emitted manifest digest before producing an install bundle. The always-run
  artifact upload retains privacy evidence even if a later step fails. A failure
  after any push can leave a partial candidate; inspect it and choose a fresh
  version rather than retrying over an existing tag. GHCR has no transaction
  spanning both packages; do not race out-of-band publishers or visibility edits.
- Emits provenance/SBOM attestations and packages immutable digest references
  with an outer SHA-256 checksum. It does not create a GitHub Release or change
  a running server. Actions artifacts expire after 30 days; retain approved
  artifacts privately before then.

The coordinator performs the remote opt-in and dispatch after reviewing the local
commit/evidence; this is an operational step under the already selected policy,
not another registry decision. The coordinator enabled the publication variable
for the recorded runs; that opt-in does not itself grant package metadata access.
Repository settings must allow `contents:read` and `packages:write` for publishing,
and package Actions
access for this repository if a package already exists. Publication uses the job's
`GITHUB_TOKEN` for private repository identity, registry login and publication.
Optional `LUCID_PACKAGE_READ_TOKEN` is passed only to the Python metadata steps
and selected only for fixed personal package list/direct/versions GET endpoints.
It is never passed to build/login actions, repository checks, another owner/host,
or writes. If absent, metadata uses the job token and still fails closed on
access errors. Both known credentials are redacted and redirects are disabled;
there is no alternate-credential retry or bypass of policy checks.

The previous `release-publication` environment requirement is replaced by this
explicit owner/ref/version opt-in. GitHub [documents](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)
that required reviewers are unavailable on private repositories on Free, Pro and
Team; Free also lacks private-repository environments. An environment name alone
would not prove review. No environment or reviewer configuration is required by
this workflow, and none was created here.

Initial candidate: `v0.1.0-rc.1`, subject to the mandatory collision preflight.
Do not overwrite any published candidate tag. Installation uses manifest digests,
which differ from local Docker image IDs. Private server pulls require an account
with package read access and a classic PAT with `read:packages`, held in Docker's
credential store. The current CLI OAuth login has `repo`/`workflow`, not package
scopes; it does not establish private package pull access. See
[GitHub registry authentication](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry#authenticating-to-the-container-registry)
and [package REST permissions](https://docs.github.com/en/rest/packages/packages).

For a local review artifact, after the coordinator integrates D4:

```sh
python3 deploy/package.py --version v0.1.0-rc.1 --platform linux/arm64 \
  --backend ghcr.io/sharatvisweswara/lucid-backend@sha256:ACTUAL_64_HEX_DIGEST \
  --web ghcr.io/sharatvisweswara/lucid-web@sha256:ACTUAL_64_HEX_DIGEST \
  --output /private/review/install.tar.gz
```

Use real lowercase repository names and exact image digests. The packager refuses
mutable image tags, invalid versions, an existing output, missing D4/D5 artifacts,
or a non-executable MCP launcher. `--mcp-launcher` can select a verified launcher
from another integrated source tree; by default it uses `scripts/mcp-stdio.sh`.
It packages existing images; it neither builds nor publishes them.

## Bounded package metadata diagnosis

Two publication attempts stopped before builds on HTTP 400 from the personal
package-list endpoint. One read-only diagnostic run then observed HTTP 400
`Invalid argument.` for all five namespace-list variants (defaults, page30,
page100, newest documented API version and authenticated-user list), while the
direct selected backend request returned 404 `Package not found.`. These are
observations from run 43703655330, not a categorical claim about GitHub tokens;
none established package absence or successful metadata access. See the exact
[M4 evidence matrix](../history/server-m4-release-build-2026-11-15.md).

The separate `.github/workflows/package-access-diagnostics.yml` is manual-only,
read-only and guarded to the personal owner/private repository and exact reviewed
source SHA. It has no image build, login or publication path. It can now use the
optional `LUCID_PACKAGE_READ_TOKEN` for its same six fixed package probes,
while GH_TOKEN remains the job token for the private-repository guard. The report
labels the credential mode without its value. Output remains bounded/redacted;
single-page results never prove complete inventory or package absence. All
production owner/private/version/source and pre/post-publication checks remain
required, and a diagnostic 404 is still a failure.

### Human credential setup after local review

The local checks are complete; successful personal metadata access and private
pull authentication are still pending. Create a **personal classic PAT with
only `read:packages`** for `sharatvisweswara`. Do not grant `repo`, `write:packages`
or `delete:packages`; private repository identity and registry writes continue
using the existing repository/job credentials. GitHub documents the
[classic package-read scope and registry authentication](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry#authenticating-to-the-container-registry).

When the coordinator requests this human setup, enter the token directly into
the interactive prompts for these commands, never into chat or a command-line
argument containing the token:

```sh
gh secret set LUCID_PACKAGE_READ_TOKEN --repo sharatvisweswara/lucid
docker login ghcr.io -u sharatvisweswara
```

The [GitHub CLI secret command](https://cli.github.com/manual/gh_secret_set)
sets only the named personal repository secret; the CLI's existing authorization
is separate from the read-only PAT value being stored. At Docker's password
prompt, enter a classic package-read PAT rather than the account password;
[Docker documents this interactive login](https://docs.docker.com/reference/cli/docker/login/).
Use normal credential storage. Do not extract or reuse existing Docker auth,
print Docker config/credential-helper output, log token values, or increase token
scopes to work around a failure. No secret or Docker login has been configured
by this code change. If setup is deferred, retain the validated local images and
leave publication blocked; there is no automatic credential acquisition.

After human setup, the coordinator can review/dispatch the read-only diagnostic
at an exact reviewed SHA to verify split routing without publishing. A successful
metadata credential still does not establish collision-free/private publication,
private pulls or desktop/upgrade acceptance; those checks remain separate.

## Install without a development toolchain

The operator host needs a Docker-compatible container API, Docker CLI,
Compose v2.24.4+, POSIX shell, standard Unix utilities and SSH. The actual
2026-11-15 M4 profile is macOS 26.5.1 arm64, Docker CLI 28.1.1 and Compose 2.35.1
using context `default`, connected to **Podman Engine 6.0.2** on Fedora 44 arm64
(kernel 7.1.3-200.fc44.aarch64), with four vCPUs and about 9.7 GiB RAM. BuildKit
built the Dockerfiles; Podman's Docker-compatible API ran the containers. This
bounded configured profile passed local bundle checks; this record does not
establish Docker Desktop runtime acceptance. No engine/context switch is needed. Python, npm, uv and compilers are
unnecessary for installation; host Python 3.11+ is needed only for the standalone backup
utility. Choose a Linux image architecture matching the server. With Docker Engine, use
28+ for its localhost-published-port isolation fix; the observed Podman profile
was checked directly for private bindings. Keep the server firewall private; Docker documents the
older-engine localhost publishing caveat in
[port publishing](https://docs.docker.com/engine/network/port-publishing/).

Obtain the approved artifact and verify its outer checksum through the trusted
distribution path. Extract into a private persistent directory, such as
`/srv/lucid/releases/v0.1.0-rc.1-linux-arm64`, owned by the operator:

```sh
umask 077
# From the extracted artifact directory:
sha256sum -c SHA256SUMS
# Authenticate Docker to GHCR first if the selected packages are private.
./lucid pull
./lucid setup
# Edit operator.env: select reachable private endpoints and installed model names.
./lucid config
./lucid check-models
# Explicit download; contacts parser model repositories and may be substantial:
./lucid download-parser-models
./lucid start
./lucid diagnose
```

`pull` downloads only the three prebuilt images in `release.env`. `setup` requires
that backend image already be local and runs without a network. It writes a
random 64-hex-character Postgres password and provisions the D1 Fernet key once,
as the invoking host UID/GID, with `operator.env` mode 0600. Repeating setup
preserves both secrets. Never regenerate the password or key for an existing
library; restoring a lost key is required to decrypt connector credentials.
Optional provider/OAuth secrets belong only in `operator.env`.

Use literal settings, not shell snippets or `${...}` interpolation, in the
operator file. Never source either dotenv file into a shell. Never print resolved
Compose configuration, Docker inspection environment or the private operator
file into tickets/logs. `./lucid config` only validates silently.

The model profile is an **existing operator-managed OpenAI-compatible endpoint**,
not a bundled accelerator choice. Configure `EMBEDDING_BASE_URL`, model/dimensions
and selected `LLM_*` provider independently. Preinstall and record inference model
IDs/digests on that model server; its model weights and persistence are owned by
that server. There is no automatic cloud fallback. `host.docker.internal` is
mapped to Docker's host gateway; a model host listening only on its own loopback
will generally not be reachable from Linux containers. Use a private reachable
interface with firewall restrictions or another private endpoint; do not expose
an unauthenticated model listener to the Internet. `check-models` tests listings,
not inference quality/throughput. It contacts only the explicitly selected endpoints.

## Migration ordering and failure behavior

Use `./lucid start` for every first install and upgrade. It stops API, worker
and web, starts/waits for Postgres, runs the explicit one-shot migration command,
and starts application services **only if migration exits zero**. Migrations run
Alembic first and then Procrastinate's queue schema. `./lucid migrate` performs
only the stop/database/migration steps. Compose also declares migration-success
dependencies; startup never hides migrations inside API/worker entrypoints.

A migration failure returns nonzero and leaves API, worker and web stopped,
while preserving Postgres, volumes and configuration. Inspect `./lucid logs`
and the migration output privately. A failed migration may have already committed
schema changes: there is no automatic schema/image rollback. Resolve the error
and rerun the matching candidate, or follow the verified backup restore process
into an isolated target. Never use `docker compose down --volumes` on an install.
Do not bypass the wrapper with `up --no-deps` in normal operation.

`./lucid stop` preserves all data. `./lucid start` reruns idempotent migrations;
container/host restarts use the already selected images and do not pull or rotate
keys. `./lucid status`, `logs [service]`, and `diagnose` show container status,
bounded Docker logs and D2 readiness respectively. Docker log rotation is 3 x
10 MB per service. API container health uses `/api/health/live`; missing models
or a stopped worker make `/api/health/ready` fail without blocking library routes.
Bootstrap is a separate compatibility handshake.

## Connect a separate Mac/client through authenticated SSH

Keep the server ports at their defaults in `release.env`. The only published
listeners are **127.0.0.1:8000 (API)** and **127.0.0.1:4173 (web)**. Postgres,
worker and migration publish no host ports; no model service is installed here.
The private boundary assumes trusted local OS users, trusted containers/Docker
administrators, and a trusted operator client. The API has no application login.

Use an existing SSH account with key authentication, verify its host key through
a trusted channel, and restrict server/firewall access to the operator. From the
separate Mac:

```sh
ssh -N -T -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 \
  -L 127.0.0.1:8000:127.0.0.1:8000 \
  -L 127.0.0.1:4173:127.0.0.1:4173 operator@your-private-server
```

Open `http://127.0.0.1:4173` on the Mac and choose
`http://127.0.0.1:8000` as the backend origin. The browser sends requests through
SSH to the remote server, so the image's initial loopback suggestion works without
rebuilding web assets for each hostname. Existing independent desktop/HTTP CLI
clients can select that same loopback API origin. For MCP, use the
[MCP guide](https://github.com/sharatvisweswara/lucid/blob/c4a46f7bf90165d80412e66851b52771eea7cfd5/docs/guides/mcp.md)
and the fixed `mcp-stdio.sh` launcher. It does not expose a remote HTTP MCP endpoint.

If local ports conflict, use different client-side forwarding ports (for example
18000 and 14173), open web at `http://127.0.0.1:14173`, and enter backend origin
`http://127.0.0.1:18000`. The template permits loopback browser origins and the
desktop origins. For a deliberately restricted browser policy, set exact
`CORS_ORIGINS` and narrow `CORS_ORIGIN_REGEX` to your chosen local origin. A saved
client origin is local to that client; edit it in onboarding/settings if changed.
CORS is a browser policy, not authentication.

TLS terminates nowhere in this profile: HTTP travels only on trusted loopback
links and the remote leg is encrypted/authenticated by SSH. Forwarding carries
ordinary HTTP and SSE directly, with no reverse-proxy buffering or short proxy
idle timeout. Keep the tunnel alive during long chat/ingest streams. Closing it
makes the remote endpoint unavailable; reconnect the tunnel and retry the client.
Do not bind ports to `0.0.0.0` to work around a failed tunnel. A public HTTPS origin,
reverse proxy, OAuth callback/Slack Events ingress or always-on unattended remote
access requires a separate reviewed access/TLS decision; the bundle does not
make those externally accessible.

## Persistence, backup and candidate changes

| State | Policy |
| --- | --- |
| `${LUCID_PROJECT}_database` Docker volume | Required durable Postgres data, corpus bytes, vectors, queue, connector ciphertext and schema. Keep stable project name across release directories. |
| Private `operator.env` | Required durable encryption key, DB password, model/provider/OAuth settings; back up privately with database. Never package a live file into install artifacts. |
| `${LUCID_PROJECT}_parser-cache` Docker volume | Rebuildable parser/model assets; shared by migration/API/worker. `DOCLING_CACHE_DIR`, `HF_HOME`, `TORCH_HOME` and `XDG_CACHE_HOME` point under `/var/cache/lucid`. |
| External inference model server | Separately persisted weights/configuration and model IDs/digests; not a Compose-managed cache or backup payload. |
| `release.env` / original artifact | Retain selected image digests, source revision, architecture, project/port choices and checksums with private deployment records. Keep matching image IDs available for D4 restore. |

Parser downloads are explicit via `download-parser-models`; normal application
PDF conversion can also download missing default assets lazily if not warmed.
The `download-parser-models` command warms layout/tableformer/rapidocr, but it
**does not alone warm PDF structure-aware chunking**. Docling's default
HybridChunker also requires tokenizer/config files from
`sentence-transformers/all-MiniLM-L6-v2` in `HF_HOME`. The M4 acceptance probe used
revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`: `config.json`,
`sentence_bert_config.json`, `special_tokens_map.json`, `tokenizer.json`,
`tokenizer_config.json`, and `vocab.txt` (698,882 bytes total, no model weights).
It also selected `DOCLING_ARTIFACTS_PATH=/var/cache/lucid/docling/models` for the
downloaded layout/table/OCR assets. Put that setting in the private operator file
when using this warmed profile; the API and worker must use the same cache.

Hugging Face [documents revision-pinned and file-filtered downloads](https://huggingface.co/docs/huggingface_hub/guides/download).
A bounded explicit tokenizer-cache provisioning command, using the selected
backend and its existing cache volume after `setup`, is:

```sh
docker compose --env-file release.env --env-file operator.env -f compose.yaml \
  run --rm -T --no-deps --pull never migrate \
  timeout 180 /app/.venv/bin/python - <<'PY_TOKENIZER'
from pathlib import Path
from huggingface_hub import snapshot_download
revision = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
files = ["config.json", "sentence_bert_config.json", "special_tokens_map.json",
         "tokenizer.json", "tokenizer_config.json", "vocab.txt"]
snapshot = Path(snapshot_download("sentence-transformers/all-MiniLM-L6-v2",
                                revision=revision, allow_patterns=files, max_workers=2))
assert sum((snapshot / name).stat().st_size for name in files) == 698882
# HybridChunker's default resolves main; select this exact cached revision offline.
reference = snapshot.parent.parent / "refs" / "main"
reference.parent.mkdir(parents=True, exist_ok=True)
reference.write_text(revision)
print("Tokenizer cache prepared; no inference weights downloaded")
PY_TOKENIZER
```

This explicit command is a provisioning recipe, not a new executed download in
the build evidence; the acceptance harness independently verifies pinned file
blob IDs and offline normalize/chunk behavior. Runtime online resolution can
refresh the default tokenizer's `main` reference; retain the verified snapshot
and record cache revisions. Do not infer complete offline support from cache
markers or the parser-download command alone. Cache capacity needs monitoring and
the required repositories must be reachable for downloads. This bundle does not
claim general offline PDF acceptance or pin every upstream model revision. Record the warmed model snapshots for a candidate;
clear/rebuild only the parser-cache volume while services are stopped, never the
database volume. Keep optional cache backups separate from required library/key
backups. Restart preserves caches; a cache marker check does not establish that
all actual PDF assets have been downloaded.

The artifact includes the D4 script unchanged. From the install directory use:

```sh
COMPOSE_ENV_FILES="$PWD/release.env,$PWD/operator.env" \
python3 backup_restore.py backup --project lucid --compose-file "$PWD/compose.yaml" \
  --env "$PWD/operator.env" --database lucid --image YOUR_EXACT_INSTALLED_BACKEND_IMAGE \
  --archive /private/backups/library-candidate.tar
```

Adjust the explicit project if changed. `COMPOSE_ENV_FILES` supplies the same
interpolation inputs to the unmodified utility's Compose calls; see
[Compose's environment-file setting](https://docs.docker.com/compose/how-tos/environment-variables/envvars/).
Read `backup-restore.md` before use. The baseline restores only exact matching app
and Postgres image IDs into an explicitly fresh isolated target, leaving API and
worker stopped for review. It is not a general versioned-upgrade acceptance claim.

Before changing a real install, take and verify a private backup, retain old
artifacts/images, and stop services. Extract the new artifact into a fresh private
release directory; copy the original `operator.env` privately and preserve project
name, ports, and architecture in the new `release.env`. Pull the selected images,
then use `start` for ordered migrations. Never run both release directories for
the same project simultaneously. An incompatible schema needs isolated restoration
of the pre-upgrade backup; a blind Alembic downgrade is not a general rollback.

## Local evidence and remaining release acceptance

`deploy/verify-bundle.sh` is a developer fixture check, not an operator prerequisite.
It requires local prebuilt images, Docker, host Python and curl, creates a unique
project with dynamically assigned loopback HTTP ports, uses local model listings
and synthetic disabled connector credentials, and removes only its own resources.
It exercises setup preservation, resolved Compose privacy/no-build rules, real
D2 liveness/readiness, nginx SPA serving, separate-worker decryption, restart of
DB/key/cache state, forced migration exit 73 after a previous success, and recovery.
No actual model inference, live source integration or paid call occurs.
`deploy/verify-cold-install.sh` separately stubs Docker and verifies that the
documented first `pull` works with only `release.env`, validates all image/platform
selections before requesting any pull, and never needs operator secrets.

The earlier preparation evidence below predates the full frozen M4 build; see
[the M4 build record](../history/server-m4-release-build-2026-11-15.md) for current
image identities and verification. Earlier evidence identified **linux/arm64**
but called the engine Docker Desktop without establishing its identity. Current
inspection identifies the Podman profile above; retain that correction when
interpreting the old local image evidence.
The backend smoke image reuses D1's CPU-compatible dependency image with current
D2 source/migrations/scripts copied in; this is not a full build of the pinned
release Dockerfile. The nginx web image is built from `web/Dockerfile`. Record
exact local image IDs and completed commands in the coordinator's acceptance
record. The completed preparation check used backend
`sha256:d5fb1db289ad5edc20f6ee1d525fa298c87197dff20d39d1d8b923ff87a1be85`
and web
`sha256:3f72b4aa7c8a378f0efca5e11d93f1a7931efa96872cca6adc2cf79d6afbbab7`;
these are local image IDs, not published registry manifest digests:

```sh
LUCID_BUNDLE_TEST_BACKEND=lucid-d3-bundle-smoke-api \
LUCID_BUNDLE_TEST_WEB=lucid-d3-bundle-smoke-web deploy/verify-bundle.sh
deploy/verify-cold-install.sh
actionlint .github/workflows/server-images.yml
shellcheck deploy/lucid deploy/verify-bundle.sh deploy/verify-cold-install.sh
```

Both amd64/arm64 **template** artifacts also passed `compose config --quiet` and
payload checksum/D4 byte-preservation checks using synthetic manifest references;
that does not test either published image.

The final narrow D4 bundle backup smoke passed with the unchanged script from
`7c89b81e0edf75275f58deb5615218ef14407371`, explicit JSON `CORS_ORIGINS`, and
`COMPOSE_ENV_FILES` selecting both artifact/operator files. It verified a private
mode-0600 archive, all backup payload checksums, the exact operator file including
JSON CORS, source API/worker resume, API bootstrap availability and retained
worker credential decryptability. The disposable project was
`lucid-bundle-1794726615-57701`; its containers, volumes and private fixture
files were removed. It reused the same backend/web image IDs above and Postgres
local image ID
`sha256:ea96e1a928194d1e68177f53a4d05cf972ce6bbf2eeff6d7e94b447b95c6395c`.
No image builds, pulls, real sources or paid calls were needed:

```sh
LUCID_BUNDLE_TEST_BACKEND=lucid-d3-bundle-smoke-api \
LUCID_BUNDLE_TEST_WEB=lucid-d3-bundle-smoke-web \
LUCID_BUNDLE_TEST_BACKUP_ONLY=1 \
LUCID_BUNDLE_TEST_BACKUP_SCRIPT=/Users/sharat/Projects/lucid/scripts/backup_restore/backup_restore.py \
  deploy/verify-bundle.sh
```

`LUCID_BUNDLE_TEST_BACKUP_ONLY=1` skips the already completed broad lifecycle checks after creating
a fresh synthetic credential fixture. The unchanged current D4 script and guide
also passed byte-preservation and every install payload checksum check, using
synthetic registry manifest references solely to exercise packaging. The private
operator file is excluded from install artifacts. Verified source file SHA-256:

| Packaged file | SHA-256 |
| --- | --- |
| `backup_restore.py` | `9c1183badf50ad2b74e11188b37796397e1bb591151252abf78c5a6ac325969c` |
| `backup-restore.md` | `3fe143d3ea3ee00fd931018e51ee29a5ece0bcf23391c1673189ae18ce5213d9` |

The bundle packager also verified the settled D5 launcher from
`c4a46f7bf90165d80412e66851b52771eea7cfd5`. Source, tar member and extracted
`mcp-stdio.sh` match byte-for-byte and retain mode **0755**, beside `release.env`,
`compose.yaml` and the operator template. Its SHA-256 is
`aaf19b64e89bc4fd25667e78313b57c51cc496176a6ee53f8f0bc950e38045d6` and is
included in `SHA256SUMS`; every package payload checksum passed. The D4 script
and guide still match unchanged, and a missing or non-executable launcher is
rejected before any output archive is created. These packaging checks used
synthetic image manifest references and removed their temporary review artifact;
they establish no released artifact digest or new MCP runtime acceptance.

This establishes local bundle backup compatibility for the tested image, not a
new restore/upgrade or released-artifact acceptance claim. Native Linux amd64,
the workflow run, package publication/pull permissions,
a real separate-host SSH tunnel, real desktop/AI-client sessions,
real parser asset downloads/PDF conversion and
note/URL/PDF ingestion with cited retrieval through released artifacts remain
unverified. No supported hardware or released-product claim follows from this check.

Primary pin references: [Docker build action](https://github.com/docker/build-push-action),
[Buildx releases](https://github.com/docker/buildx/releases),
[BuildKit releases](https://github.com/moby/buildkit/releases),
[uv Docker guidance](https://docs.astral.sh/uv/guides/integration/docker/),
[official Python images](https://github.com/docker-library/python),
[Node images](https://github.com/nodejs/docker-node),
[nginx images](https://github.com/nginx/docker-nginx), and
[pgvector images](https://github.com/pgvector/pgvector#docker).
Action commit pins were resolved from their upstream GitHub tag refs; image
index digests were resolved from the upstream registries with `imagetools inspect`.
Review dependency/base-image updates explicitly rather than replacing pins with
mutable installer scripts.
