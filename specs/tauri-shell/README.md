# Tauri Shell — Master Plan

## Context

Hermione already has the hard part: a local launcher that starts embedded
Postgres, migrates, runs FastAPI, and starts the worker. The desktop feature
should add a native shell, not another backend. Success means `npm run tauri:*`
can build or run a Tauri app that delegates backend startup to a sidecar.

## Scope

**In:** Tauri v2 scaffold, sidecar executable, Python desktop backend command,
package/task scripts, focused tests, and docs.

**Out:** installer notarization/signing, bundled Python runtime, new UI
screens, new API routes, and database schema changes.

## Architecture

```text
┌──────────────┐      loads       ┌──────────────┐
│ Tauri window │─────────────────▶│ Built web UI │
└──────────────┘                  └──────┬───────┘
        │                                 │ HTTP /api
        │ starts sidecar                  ▼
        ▼                          ┌──────────────┐
┌──────────────────┐               │ FastAPI API  │
│ hermione-backend │──────────────▶│ + worker     │
└──────────────────┘               └──────┬───────┘
        │                                 ▼
        └────────────────────────▶ Embedded Postgres
```

## Sensitive surface inventory

- `src/hermione/launcher.py`: add reusable desktop backend runner.
- `src/hermione/cli/app.py`: expose `desktop-backend` CLI command.
- `web/package.json`: add Tauri scripts and dependencies.
- `web/vite.config.ts`: preserve Vite proxy behavior for dev.
- `src-tauri/`: native shell and sidecar wiring.
- `tests/test_launcher.py`: command and env behavior.

## Phases

### Phase 1 — Backend sidecar contract

Goal: expose one Python CLI command that starts backend-only runtime and emits a
ready line.

Steps: refactor the `up` implementation into a reusable launcher runner, add
`desktop-backend`, and test command/env construction.

Rollback: revert launcher/CLI/tests.

### Phase 2 — Tauri shell and sidecar binary

Goal: add Tauri v2 scaffold that builds the web UI and starts the sidecar.

Steps: create `src-tauri`, add Rust app startup, add Rust sidecar bridge, add
package scripts and binary prep script.

Rollback: remove `src-tauri` and web package script/dependency changes.

## Risk audit

- Sidecar invocation can fail if `uv` is not on PATH. Acceptable for this local
  developer feature; production installer bundling is out of scope.
- The UI must use the HTTP client in desktop builds. Package scripts set
  `VITE_DATA_CLIENT=http`.
- Backend readiness must be explicit. The sidecar command will print
  `HERMIONE_DESKTOP_READY <url>` after the API port is accepting connections.

## Decisions made

- Reuse the launcher as the only backend process manager.
- Use a Rust sidecar binary instead of a shell script.
- Keep same-origin `/api` in packaged mode by relying on FastAPI static serving.
- Avoid changing React app structure.

## TDD plan

- Add launcher unit tests for desktop CORS origins and desktop command behavior.
- Run the new tests RED before implementation.
- Run `task test -- tests/test_launcher.py` and web/Tauri build checks after.

## Verification criteria

- `task test -- tests/test_launcher.py` passes.
- `npm run build` in `web/` passes with `VITE_DATA_CLIENT=http`.
- `cargo check` in `src-tauri/` passes.
- Tauri config declares `hermione-backend` as an external sidecar.
