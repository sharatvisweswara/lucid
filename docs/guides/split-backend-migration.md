# Migration Note: `local-legacy` → `split-backend`

Hermione moved from a single packaged local unit to a standalone backend with
independent frontend clients. This note records what changed and which
capabilities differ between the old and new models, so behavior that is
intentionally dropped is not mistaken for a regression.

The full design is in the
[backend/frontend separation plan](../history/backend-frontend-separation.md).

## The two models

- **`local-legacy`** — the previous shape. One runtime owned embedded Postgres
  (`pgembed`), migrations, the API, the worker, and the dev UI launch. The
  desktop app started and stopped the backend through a Tauri sidecar. The CLI
  imported service functions and mutated backend state directly.
- **`split-backend`** — the current shape. The backend is a standalone Docker
  service (Postgres + API + worker). Web, desktop, and the user-facing CLI are
  pure HTTP clients that select a backend origin at runtime and never own
  database or worker lifecycle.

`local-legacy` no longer exists in the codebase. `pgembed`, the launcher's
embedded Postgres helpers, and the desktop sidecar were removed once
`split-backend` could carry the core flows. The names are kept here only to
describe the capability differences across the migration.

There is no runtime mode flag. The connector limits below are unconditional in
the current backend, not toggled by a setting. (An early `deployment_mode` label
was added and then removed as dead weight, since `split-backend` is the only
shape the code supports.)

## Capability matrix

| Capability | `local-legacy` | `split-backend` |
|---|---|---|
| Documents / query / graph / triage | Supported | Supported |
| Web client onboarding to a backend endpoint | N/A | Supported |
| Desktop without a sidecar | N/A | Supported |
| CLI over HTTP for user-facing commands | N/A | Supported |
| RSS stream setup and polling | Supported | Supported |
| Email stream setup | Supported | Unsupported over HTTP |
| GitHub stream setup | Supported | Unsupported over HTTP |
| Jira stream setup | Supported | Unsupported over HTTP |
| Credential-backed stream polling | Supported | Unsupported unless a shared backend secret store is added |
| Backend as a separate Docker service | N/A | Supported |

`Unsupported over HTTP` means the API rejects the request with a clear
`unsupported_stream_kind` error rather than partially working. RSS is the only
stream kind the HTTP surface accepts.

## Why credentialed connectors are limited

Email, GitHub, and Jira ingestion resolve secrets through the backend's local OS
keyring. That does not map cleanly to separate `api` and `worker` containers,
which would each need access to the same secrets. Until a shared backend secret
store exists, those connectors stay backend-admin-only:

- Their setup is available through admin-local CLI commands run inside the
  backend environment, not through the public HTTP client surface.
- In split Docker deployments their HTTP endpoints reject setup outright.

A shared secret store is deferred to a later feature. Clear rejection now is
better than hidden partial support.

## What clients must do differently

- Store one backend **origin** (e.g. `http://127.0.0.1:8000`), not a baked API
  path. Clients derive API URLs from that origin.
- Treat an endpoint change as a data-boundary change: recreate the runtime
  client and drop or namespace caches keyed by endpoint, so data from one
  backend never leaks into a session pointed at another.
- Never assume a co-started backend. The web app and desktop shell both start as
  clients and prompt for an origin; the CLI requires `hermione endpoint set`
  before user-facing commands run.

See [backend-deployment.md](backend-deployment.md) for running the backend and
[dev-setup.md](dev-setup.md) for the local development flow.
