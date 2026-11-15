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

There is no runtime mode flag. The split backend is the only supported
runtime. The original credentialed-connector limitation was subsequently
removed by the shared encrypted-secret store and dedicated setup endpoints.

## Current capability matrix

| Capability | Current split backend |
|---|---|
| Documents / query / graph / triage | Implemented |
| Web/Tauri onboarding to a backend origin | Implemented, including startup validation and recovery |
| CLI over HTTP | Implemented for user-facing commands |
| RSS setup and polling | Implemented |
| Email / GitHub / Jira setup | Dedicated HTTP endpoints; requires shared encryption-key configuration |
| Credential-backed polling | Shared database ciphertext; API and worker require the same key |
| Slack summary streams | Implemented; OAuth configuration and real-workspace release checks remain |
| Durable chat execution | Procrastinate jobs with replay, cancellation, and retry |
| MCP | Existing stdio server calls services directly; needs backend/database configuration |

The generic stream-creation endpoint remains RSS-only by design. Other sources
use dedicated credential-aware routes, so generic-route restrictions do not
mean those sources are unsupported.

## Shared secrets and deployment

Connector secrets now live encrypted in Postgres. Both API and worker resolve
them through `hermione.secrets` using `HERMIONE_ENCRYPTION_KEY`; backend OS
keyring lookup remains a legacy fallback, not the required deployment model.

The stock Compose file does not yet provision or pass the encryption key and
Slack OAuth settings. Configure those values privately for the appropriate
services; do not put them in frontend configuration or treat a host `.env` as
automatic container injection. See [backend deployment](backend-deployment.md).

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
