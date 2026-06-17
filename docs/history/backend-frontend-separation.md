# Backend / Frontend Separation Plan

## Status

Implemented in commit `a3c24e9` ("feat: split backend runtime from clients"),
with Phase 9 doc cleanup following. All phases are now complete. This replaced
the earlier "single packaged local unit" direction with a cleaner split: one
standalone backend, multiple independent frontends.

Deviations from the original plan:

- The dual operating-mode toggle from decision #10 (`local-legacy` vs
  `split-backend` as a runtime switch) was not built as a behavior switch. A
  `deployment_mode` setting exists (default `split`) and is surfaced through
  `/api/bootstrap` and the CLI, but it is an informational label only.
  Email/GitHub/Jira connector setup is hard-disabled over HTTP via
  `_unsupported_stream_error` in `src/hermione/api/routers/streams.py`
  regardless of that value; credentialed connector setup remains available only
  through admin-local CLI commands. This matches the rollout note ("ship
  split-backend") and means the `local-legacy` column in the feature matrix is
  now effectively N/A — `local-legacy` no longer exists in the codebase.
- Phase 6 ships `task db:reset` (removes the Postgres volume) instead of a
  separately named `task backend:reset-db`. Functionality is equivalent.
- The persistent Postgres volume is named `hermione-postgres`, not the
  `hermione-pgdata` name suggested in the target architecture.

Phase 9 docs landed:

- Backend deployment guide: `docs/guides/backend-deployment.md`.
- Migration note: `docs/guides/split-backend-migration.md`.
- `pgembed` plan moved to `docs/history/pgembed-postgres.md` with a superseded
  banner.

## Problem

Hermione is currently coupled around one local runtime:

- `src/hermione/launcher.py` owns embedded Postgres via `pgembed`, migrations,
  API startup, worker startup, and the dev UI launch path.
- `src-tauri/` assumes the desktop app starts and stops the backend through a
  sidecar and waits for a machine-readable ready line.
- The web client's HTTP path still assumes a compile-time base URL or a local
  Vite proxy, not a user-selected backend endpoint.
- The CLI imports service functions directly and modifies backend state without
  going through a network boundary.

That shape is convenient for one machine, but it is the wrong seam if the
backend must later live elsewhere. The product boundary should be simpler:

1. Backend runs on its own.
2. Frontends connect to a backend origin.
3. Frontends never own database or worker lifecycle.
4. User-facing CLI commands use the same backend API as the GUI clients.

## Settled decisions

### 1. Backend becomes a standalone deployable service

The backend is the API, worker, migrations, and Postgres runtime. For local
development and self-hosting, Docker Compose is the primary deployment shape.
For later cloud work, the same backend image and env contract should carry over.

The API listen address and published port must be configurable. In containerized
mode, the API should bind to `0.0.0.0`, not loopback-only.

### 2. Frontends become pure clients

Web and desktop should only know how to:

- collect a backend origin during onboarding,
- validate it,
- store it locally,
- reconnect on next launch,
- let the user change it later.

No frontend should start, stop, or supervise the backend.

### 3. Use one small bootstrap contract

Every frontend should validate an endpoint the same way. Add one lightweight
backend bootstrap endpoint, for example `GET /api/bootstrap`, returning:

- app name
- backend version
- API compatibility version
- capability flags already exposed by the API

This is the contract the onboarding flow probes before saving an endpoint.

### 4. Saved endpoint means backend origin, not a baked API path

Store one backend origin such as `http://127.0.0.1:8000`. Clients should derive
API URLs from that origin, not ask the user to type `/api` manually.

When the endpoint changes, the app must treat that as a data-boundary change:

- recreate the runtime client
- clear or namespace caches by endpoint
- drop in-memory session state tied to the old backend

No data from backend A should survive an endpoint switch to backend B.

### 5. Separate backend means JSON API by default

The target backend should default to serving JSON API only. Do not keep the
current implicit "serve `web/dist` when present" behavior as the primary path.

That means:

- explicit CORS config for browser clients
- no same-origin assumption baked into the backend
- web and desktop builds own their own frontend assets

If we later want an optional bundled web distribution, treat that as a separate
deployment mode, not the default architecture.

### 6. Credentialed connector setup stays backend-admin-only for this pass

Hermione's email, GitHub, and Jira connectors currently depend on backend-local
secret resolution through the OS keyring. That does not map cleanly to separate
`api` and `worker` containers.

Keep the first pass simple:

- RSS remains a normal remote-client feature.
- Email, GitHub, and Jira connector setup become backend-admin-only until a
  shared backend secret store exists.
- In split Docker/backend deployments, disable those connector kinds entirely
  unless a shared backend secret store is present for both `api` and `worker`.

Do not promise remote credential management in this pass.

### 7. The CLI must split into two roles

The current Python CLI is not just a launcher. It contains:

- user-facing corpus commands (`ingest`, `docs`, `query`, `graph`, `triage`)
- stream configuration commands (`feed`, `mailbox`, `github`, `jira`)
- backend/operator commands (`worker`, `db`, runtime management)

Treat this as two products that happen to share one file today:

- a remote client CLI that talks to the backend API
- a backend operator/admin surface that remains local to the backend runtime

Do not try to preserve the current "one CLI does everything directly" shape.
That is the coupling we are trying to remove.

### 8. Scope this change to current clients first

Web, desktop, and the user-facing part of the CLI are in scope for this work.
Mobile is future work, so this plan defines its contract but does not build it.

### 9. Data persistence must be explicit and durable

Return to Docker-backed Postgres with a persistent named volume. Normal backend
shutdown must never delete data. Data destruction should only happen through an
explicit reset command that removes the volume on purpose.

### 10. Use an explicit temporary mode split during migration

Do not block the whole architecture change on connector-secret redesign.

For a transition period, Hermione has two operating modes:

- `local-legacy`: existing local/runtime-owned behavior while the migration is in progress
- `split-backend`: standalone backend plus clients, with narrower connector support

The important rule is honesty:

- `split-backend` ships only the features that work cleanly across the new boundary
- secret-backed connector flows are temporarily unsupported there

This keeps the main architecture change moving without faking a secret solution.

## Target architecture

### Backend

- `db`: Postgres + pgvector, running in Docker with a persistent volume
- `api`: FastAPI container
- `worker`: procrastinate worker container
- `migrate`: one-shot command run explicitly before `api` and `worker`

The backend image should be stateless. Postgres owns persistence.

### Frontends

- Web app loads, checks for a saved backend profile, and shows onboarding if missing.
- Desktop app loads the same frontend bundle and uses the same onboarding flow.
- CLI stores one backend origin locally and uses a small HTTP client.
- All clients build API requests from runtime endpoint state, not a module-level constant.

### Non-goals for this pass

- authentication between frontend and backend
- mobile implementation
- remote credential management for keyring-based connectors
- reworking the MCP server architecture

## Temporary feature matrix

This matrix is the temporary product contract during migration.

| Capability | `local-legacy` | `split-backend` |
|---|---|---|
| Documents / query / graph / triage | Supported | Supported |
| Web client onboarding to backend endpoint | N/A | Supported |
| Desktop without sidecar | N/A | Supported |
| CLI over HTTP for user-facing commands | N/A | Supported |
| RSS stream setup and polling | Supported | Supported |
| Email stream setup | Supported | Unsupported for now |
| GitHub stream setup | Supported | Unsupported for now |
| Jira stream setup | Supported | Unsupported for now |
| Credential-backed stream polling | Supported | Unsupported unless a shared backend secret store is added |
| Backend runs as separate Docker service | N/A | Supported |

`Unsupported for now` means the product should fail clearly, not partially work.

## Migration strategy

Do this in order. The point is to add the new seam before deleting the old one.

### Phase 1 — Add the backend bootstrap seam — DONE

Goal: make backend selection a first-class product concept.

Backend work:

- Add `GET /api/bootstrap` as a thin adapter over existing config/capabilities.
- Include a minimal compatibility field so future cloud deploys can reject too-old clients cleanly.
- Keep `GET /api/capabilities` intact; `bootstrap` is for connection setup, not general feature reads.

Frontend/client work:

- Refactor `web/src/data/http/client.ts` from one `BASE_URL` constant to a
  client factory such as `createHttpDataClient(baseUrl)`.
- Prepare the CLI to use the same backend-origin idea.
- Preserve the existing mock client path for local UI-only work, but make it
  dev/test-only rather than a shipped default.

Acceptance criteria:

- A client can probe an arbitrary backend origin before saving it.
- Runtime clients can be recreated from stored endpoint state without a rebuild.
- There is a contract test for `/api/bootstrap`.

### Phase 2 — Lock the backend boundary early — DONE

Goal: remove hidden coupling before client rewrites begin.

Make these decisions explicit in code and docs:

- saved endpoint is backend origin, not full API path
- backend default mode is JSON API only
- CORS is explicit and environment-driven
- credentialed connector setup is admin-only for now

Backend work:

- remove or gate the implicit `web/dist` static-mount path
- introduce a clear CORS config contract for separate frontends
- document which connector flows are not remote-client features yet
- make API bind host and published port explicit deployment config

Acceptance criteria:

- Backend behavior no longer changes implicitly based on whether `web/dist` exists.
- A browser client on another origin can be supported by config alone.
- The architecture docs describe connector-secret limits explicitly.
- Containerized backend can bind on a reachable interface instead of loopback-only.
- Unsupported connector kinds in `split-backend` mode fail with clear operator-facing errors.
- CORS/static-mode tests land in this phase.

### Phase 3 — Audit the CLI surface and classify commands — DONE (folded into the Phase 4 rewrite; no separate inventory doc produced)

Goal: avoid a blind rewrite.

Before rewriting the CLI, classify each command into one of three buckets:

- `client`: should call the backend API from any machine
- `admin`: should remain local to the backend environment
- `drop or defer`: no longer worth carrying forward in the first split

Current likely shape:

- `client`: `ingest`, `docs`, `query`, `graph`, `triage`, RSS stream CRUD
- `admin`: `worker run`, `db seed`, backend lifecycle commands, migrations
- `drop or defer`: credentialed connector setup unless and until secrets are redesigned
- `needs decision`: cursor-reset and any command with no clean HTTP equivalent yet

Output of this phase:

- a command inventory
- missing API surface needed by the client CLI
- explicit list of admin-only commands
- explicit list of deferred credentialed stream commands
- explicit mapping from each command to `local-legacy` vs `split-backend`

Do not start rewriting command implementations until this classification exists.

### Phase 4 — Rewrite the client CLI to use the backend API — DONE

Goal: make the CLI a real frontend.

Implement:

- a small Python HTTP client for Hermione's API
- endpoint config storage under the user's app-data directory
- explicit CLI onboarding commands such as:
  - `hermione endpoint set <url>`
  - `hermione endpoint show`
  - `hermione endpoint clear`
  - `hermione endpoint test`
- first-use guidance when a client command is run without a configured endpoint

Rewrite `client` commands to call HTTP instead of importing service functions
directly.

Important constraints:

- keep output shapes as stable as practical
- add API endpoints only where the command is worth keeping as a remote client feature
- do not tunnel backend-only commands through the public client seam just to preserve parity
- do not include email/GitHub/Jira credential setup in the remote client surface yet

Acceptance criteria:

- A user can point the CLI at a remote backend and use core corpus operations.
- CLI reads and writes no database state directly for `client` commands.
- Backend/operator commands are clearly separated from client commands.
- CLI onboarding is one explicit endpoint config flow, not hidden implicit state.
- CLI endpoint-config and HTTP-client tests land in this phase.

### Phase 5 — Build onboarding and endpoint settings in the web app — DONE

Goal: make the browser frontend obey the new seam.

Implement:

- a first-run onboarding screen that asks for a backend origin
- a connection test using `/api/bootstrap`
- local persistence of the chosen endpoint
- a settings affordance to view, edit, re-test, or clear the endpoint
- endpoint-aware cache invalidation or query namespacing

Suggested defaults:

- suggest `http://127.0.0.1:8000`
- optionally also suggest `http://localhost:8000`

Keep this product flow small. One backend profile is enough for the first pass.
Do not build multi-profile switching, discovery, or account systems yet.

Acceptance criteria:

- Fresh web launch with no saved endpoint lands in onboarding.
- Valid endpoint proceeds into the app.
- Invalid endpoint shows a clear connection error.
- User can change the endpoint later without rebuilding the app.
- Switching endpoints does not leak cached data from the previous backend.
- Shipped web builds default to runtime HTTP mode, not mock data mode.
- Endpoint-switch cache-isolation tests land in this phase.

### Phase 6 — Reintroduce a standalone Docker backend — DONE (ships `task db:reset` in place of `task backend:reset-db`)

Goal: restore a simple deployable backend independent from any frontend.

Add:

- `docker-compose.yml`
- one backend `Dockerfile`
- env examples for backend deployment
- task wrappers such as:
  - `task backend:up`
  - `task backend:down`
  - `task backend:logs`
  - `task backend:migrate`
  - `task backend:reset-db`

Compose shape:

- `db` uses a persistent named volume such as `hermione-pgdata`
- `api` and `worker` reuse the same application image
- `migrate` runs explicitly against the same image and env

Important: keep migrations as an explicit step, not hidden inside long-running
process startup. That is simpler locally and translates better to cloud release
work later.

Acceptance criteria:

- Backend can be started without the web app or desktop app.
- Bringing the stack down and back up preserves data.
- Resetting data is a separate explicit action.
- Browser clients can connect through configured CORS rules.
- Containerized API is reachable from outside the container.
- Split deployment exposes only the supported feature matrix and rejects unsupported connector paths clearly.
- Backend compose/migration smoke tests land in this phase.

### Phase 7 — Move desktop onto the same client seam — DONE

Goal: make desktop just another frontend.

Desktop work:

- Remove the sidecar startup path from `src-tauri/src/main.rs`.
- Remove the Rust sidecar bridge under `src-tauri/sidecars/hermione-backend/`.
- Remove the `HERMIONE_DESKTOP_READY` protocol and `desktop-backend` CLI path.
- Simplify Tauri startup so it loads the frontend immediately.

Frontend work:

- Reuse the web onboarding flow inside the desktop shell.
- Persist the selected endpoint locally in the desktop app's web storage for now.

Do not replace the sidecar with another hidden local supervisor. The point is to
delete that responsibility from desktop.

Acceptance criteria:

- Desktop starts with no backend running.
- Desktop onboarding can connect to any reachable backend origin.
- Quitting desktop does not affect backend lifecycle.
- Desktop no-sidecar startup smoke tests land in this phase.

### Phase 8 — Remove `pgembed` and embedded-runtime code — DONE

Goal: delete the machinery that no longer matches the product boundary.

Remove or simplify:

- `pgembed` dependency from `pyproject.toml` and `uv.lock`
- embedded Postgres helpers in `src/hermione/launcher.py`
- `hermione up` behavior that owns database lifecycle
- tests that assert `pgembed` or sidecar behavior
- docs that present embedded Postgres as the default model

Keep:

- manual backend process commands (`task api`, `task worker`, migrations) for development
- backend-side CLI operations that are still useful to operators

At the end of this phase, Hermione should no longer imply that the desktop app
or launcher owns the data store.

### Phase 9 — Repair tests and docs around the new split — DONE

Goal: make the new operating model easy to understand and safe to maintain.

Tests to finish:

- [x] replace remaining `pgembed` launcher tests with Docker/backend-config tests
      (`test_launcher.py` removed; `conftest.py` reworked; CORS/static tests in
      `test_api_app_factory.py`, bootstrap contract test in `test_api.py`)
- [x] add any missing frontend persistence and reconnect coverage
- [x] add any missing CLI HTTP parity coverage (`test_cli_endpoint_config.py`)

Docs:

- [x] update `docs/ARCHITECTURE.md`
- [x] update `docs/guides/dev-setup.md`
- [x] update `docs/guides/api.md`
- [x] add one migration note describing `local-legacy` vs `split-backend`
      capability differences (`docs/guides/split-backend-migration.md`)
- [x] move the `pgembed` plan to history once the removal lands
      (`docs/history/pgembed-postgres.md`)
- [x] add one backend deployment guide for local Docker usage
      (`docs/guides/backend-deployment.md`)

## File map

Likely touch points:

- `src/hermione/api/app.py`
- `src/hermione/api/routers/capabilities.py`
- `src/hermione/api/routers/`
- `src/hermione/launcher.py`
- `src/hermione/cli/app.py`
- new CLI HTTP client/config modules
- connector secret handling docs/config
- backend listen-host / port config
- `pyproject.toml`
- `uv.lock`
- `Taskfile.yml`
- `web/src/data/http/client.ts`
- `web/src/data/index.ts`
- `web/src/data/hooks.ts`
- `web/src/main.tsx`
- `web/src/router.tsx`
- `web/src/pages/SettingsPage.tsx`
- new web onboarding/state files
- `src-tauri/src/main.rs`
- `src-tauri/tauri.conf.json`
- `src-tauri/sidecars/hermione-backend/`
- `web/package.json`
- new Docker files
- `tests/conftest.py`
- `tests/test_launcher.py`

## Risks and watchpoints

### 1. The current CLI is overloaded

Today `src/hermione/cli/app.py` mixes backend operations, ingestion tools, and
desktop runtime commands. When the sidecar and embedded runtime are removed,
avoid replacing them with another large launcher abstraction. Keep the split
simple: user/client commands talk HTTP; backend/operator commands stay local.

### 2. CLI/API parity will expose missing endpoints

Some current CLI commands probably have no exact HTTP equivalent, because they
were written against service functions, not a network boundary. Do not paper
over this with database backdoors. Either add the right API endpoint, re-scope
the command as admin-only, or drop it.

### 3. Credential-bearing connectors are a boundary problem, not just a UI problem

Email, GitHub, and Jira ingestion currently depend on backend-local secret
resolution. Until that backend secret model is redesigned, treat those flows as
admin-only and do not pretend they are normal remote-client features. In split
deployments, disable them entirely unless `api` and `worker` share a real
backend secret store. Clear rejection is better than hidden partial support.

### 4. Runtime endpoint state must not leak through compile-time env

If any frontend path still depends on `VITE_API_BASE_URL` or a dev-only proxy as
its real source of truth, the app will remain half-coupled. The saved runtime
endpoint must become authoritative.

### 5. Tests will need a new DB contract

The current test suite includes `pgembed`-based launcher coverage. Decide
explicitly whether DB-backed tests will use:

- a Docker-managed local test database, or
- a required `TEST_DATABASE_URL`

Do not leave this implicit.

### 6. MCP is adjacent but not the same as frontend work

The MCP server still shares service functions directly. That is fine for this
pass. Do not let this plan quietly expand into "remote everything."

## Recommended implementation order

1. Add `/api/bootstrap`.
2. Lock the backend boundary: JSON API mode, CORS contract, connector-secret scope, listen-host config.
3. Classify CLI commands into `client` vs `admin`.
4. Fill missing API surface required by the client CLI.
5. Rewrite the client CLI around HTTP and endpoint config.
6. Refactor the web HTTP client to runtime endpoint selection.
7. Add web onboarding and endpoint settings.
8. Bring back Docker backend deployment.
9. Switch desktop to the new frontend seam.
10. Remove sidecar code and `pgembed`.
11. Update tests and docs.

This order keeps one working path in place while the new one is built.

## Rollout note

The project does not need to solve secrets first to make progress.

Recommended rollout:

1. Ship `split-backend` for core read/write corpus flows plus RSS.
2. Reject email/GitHub/Jira setup and polling in `split-backend` with explicit messaging.
3. Finish the client onboarding and desktop/CLI boundary cleanup.
4. Design shared secret storage later as a separate feature.

That keeps the product coherent while reducing the largest coupling first.

## Definition of done

This change is done when all of the following are true:

- [x] Backend can run independently via Docker with persistent Postgres data.
- [x] The user-facing CLI can run against a remote backend without direct DB access.
- [x] Web app requires only a backend URL, not a co-started launcher.
- [x] Desktop app requires only a backend URL, not a sidecar.
- [x] Credentialed connector setup is either explicitly admin-only or redesigned with a real backend secret store. (Email/GitHub/Jira setup is hard-disabled in the split backend.)
- [x] `pgembed` is gone.
- [x] The default documentation describes Hermione as separate backend plus clients.

All Definition-of-Done conditions are met. The remaining open items are the
Phase 9 doc-cleanup tasks listed above, which do not block the architecture
change.
