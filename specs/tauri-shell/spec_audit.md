# Tauri Shell — Spec Audit

## What the user asked for

Build a desktop Tauri shell for Hermione and run the backend as sidecars. The
smallest useful product is a native window loading the existing web UI while a
sidecar starts the existing local backend runtime: embedded Postgres,
migrations, FastAPI, and worker.

## Industry standard / how others do this

- Tauri v2 bundles sidecars as external binaries declared in `bundle.externalBin`;
  each sidecar binary is named with the target triple for the platform.
- Vite frontends are normally configured through Tauri's `beforeDevCommand`,
  `beforeBuildCommand`, `devUrl`, and `frontendDist`.
- Desktop apps that wrap local HTTP backends usually keep one process manager
  responsible for backend lifecycle and let the UI talk over loopback or
  same-origin `/api`.

## Findings

### HIGH

#### F1. Backend lifecycle must stay single-owner
- **Spec said:** Backend should run as sidecars.
- **Problem:** A separate Tauri-side process manager for Postgres/API/worker
  would duplicate `hermione up` and make shutdown and env generation drift.
- **Recommendation:** Add a `desktop-backend` CLI path that reuses launcher
  helpers and one sidecar executable that invokes it.
- **Decision required:** No. This follows the approved diagram.

#### F2. Packaged sidecar cannot assume a developer shell script
- **Spec said:** Sidecars.
- **Problem:** Shell scripts are brittle across macOS/Linux/Windows packaging,
  and Tauri expects executable sidecar binaries named by target triple.
- **Recommendation:** Add a tiny Rust sidecar binary and a build script that
  copies it into Tauri's `binaries/` directory with the current host triple.
- **Decision required:** No.

### MEDIUM

#### F3. Desktop API URL must be discoverable before UI load
- **Problem:** The web UI defaults to `/api`; in packaged mode that only works
  if FastAPI serves `web/dist`. In dev mode Tauri loads Vite and needs the Vite
  proxy target configured.
- **Recommendation:** Compile desktop builds with `VITE_DATA_CLIENT=http` and
  keep `/api` same-origin for packaged mode. For dev, keep Vite proxying to the
  backend.

#### F4. Ollama remains an external prerequisite
- **Problem:** Bundling Ollama models would explode scope and package size.
- **Recommendation:** Keep the existing launcher preflight and fail with the
  existing clear message if Ollama or required models are missing.

### LOW

#### F5. Full release packaging is platform-dependent
- **Problem:** A local build can verify the Rust shell and web build, but
  notarization/signing and cross-platform bundled Python/uv distribution are
  later release-engineering work.
- **Recommendation:** Add working local Tauri scaffolding and a sidecar
  boundary. Document that production installer hardening is out of scope.

## Required surface coverage

- **Security:** No new auth or data-access policy. The new surface is local
  process launch and loopback HTTP only.
- **Concurrency / races:** Startup is ordered: spawn sidecar, wait for ready
  line, then load UI. Existing launcher owns child process teardown.
- **Partial failure:** Sidecar exits non-zero on migrations/Ollama/API startup
  failure. Tauri keeps the failure in stderr/log output rather than masking it.
- **Cost:** No cloud cost. Local disk/runtime cost is the existing embedded
  Postgres plus one native shell process.
- **Rollback safety:** Remove `src-tauri/`, package scripts, and the
  `desktop-backend` CLI path. No database migration or persistent schema change.

## Open questions for the user

- [INFORMATIONAL] Should release installers bundle Python/uv in the future?
  Assumption: not in this feature; this pass makes the shell and sidecar
  boundary work for local development and future packaging.
