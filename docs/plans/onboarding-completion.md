# Backend onboarding completion plan

## Status and outcome

**Implemented in `8b79339` (2026-08-20); D0 startup repair verified on
2026-11-14; final manual acceptance review remains.**
Saved-origin revalidation, explicit connection/error states, validation,
persistence safety, and retry exist with focused runtime and component tests.
The saved-origin “Checking backend…” blocker is repaired: React StrictMode
effect cleanup cancelled the first probe's result, but `startupChecked` had
already been set, so the replayed effect never launched a live probe. Startup
is now marked checked only after an uncancelled probe settles (or immediately
when no origin is stored). Cleanup still retires stale results; compatibility
validation, bounded probes, persistence, and endpoint cache boundaries remain.

### D0 verification and remaining acceptance

- Before the fix, all three added StrictMode startup/error regressions failed:
  the replay made no second probe and unavailable/incompatible endpoints stayed
  in `checking`. The original five provider tests passed, confirming their
  lifecycle coverage gap.
- Regression coverage now includes saved-origin startup/remount, cancelled and
  late probe results, Clear, endpoint replacement/Test persistence semantics,
  unavailable/incompatible failures, focused alerts, enabled Retry, and recovery
  through the real runtime and onboarding component under StrictMode.
- `cd web && npm test -- --run src/data/runtime-context.test.ts
  src/data/runtime.test.tsx src/pages/BackendOnboardingPage.test.tsx`: 35 passed.
- `cd web && npm test`: 198 passed across 42 files.
- `cd web && npm run lint`: passed with two existing warnings in
  `VirtualList.tsx` and `QuarantinePage.tsx`.
- `PATH="$PWD/.venv/bin:$PATH" npm --prefix web run build`: passed; the project
  uv environment provides Pillow for icon derivation. Generated icon changes
  are restored, with the existing bundle-size warning unchanged.
- `E2E_DATABASE_URL=postgresql+psycopg://hermione:hermione@127.0.0.1:19432/hermione_e2e
  task e2e`: all five existing workflows passed, including saved-origin reload.
  The coordinator reserved this disposable database exclusively for D0; the
  harness and its reset guard are unchanged, ports are dynamically allocated,
  and Postgres is left running.

Deployment [D0](server-deployment.md) is verified. The full onboarding plan stays
open for the manual accessibility, desktop, narrow-window, remote HTTPS/CORS,
and endpoint-switch/cache matrix below; these checks are not claimed by the
automated startup repair.

### Original planning baseline

The following section describes the baseline before `8b79339`.

Hermione already has the essential split-runtime shape: the web and Tauri
clients are pure HTTP clients, the backend is independent, and the selected
backend origin is local client state rather than backend data. This plan
finishes the onboarding experience around that existing seam. A successful
user should be able to launch the browser or desktop client, enter or accept a
backend origin, receive a verified compatibility handshake, use the app, and
recover clearly when the saved backend is unavailable or incompatible.

The work is intentionally limited to client connection UX, runtime state,
validation, persistence semantics, accessibility, and verification. It does
not revive the removed sidecar/embedded runtime model.

## Repository findings: behavior that exists today

The following behavior is present in the inspected worktree and should be
preserved unless this plan explicitly calls for tightening it:

- `RootRoute` gates normal HTTP mode behind `backendOrigin`. Mock mode
  (`VITE_DATA_CLIENT=mock`) bypasses onboarding and renders the mock client.
- `BackendOnboardingPage` shows a default origin, submits on Enter, probes the
  candidate through `GET /api/bootstrap`, and only reaches the app after the
  probe succeeds. It currently displays the thrown error text and disables the
  button while testing.
- `normaliseBackendOrigin` trims whitespace, trailing slashes, and a trailing
  `/api` suffix. `createHttpDataClient` derives the API base as
  `<origin>/api`.
- `BackendRuntimeProvider` reads and writes the single
  `hermione-backend-origin` local-storage key. It writes only after a successful
  probe, and exposes test, save, and clear operations.
- `App` keys the TanStack Query provider by endpoint. Changing the endpoint
  therefore rebuilds the query client and drops the old endpoint's in-memory
  cache.
- Settings → Backend already offers an editable origin plus Test, Save, and
  Clear actions. It reports a successful bootstrap as product name and backend
  version.
- The API exposes `/api/bootstrap` with product name, backend version, API
  version, capabilities, and supported stream kinds. API errors use the
  structured `{ error: { code, message } }` envelope where a route returns one.
- The default suggested origin is `http://127.0.0.1:8000`, configurable at web
  build time through `VITE_DEFAULT_BACKEND_ORIGIN`. Docker Compose publishes the
  API on host port 8000 and the web client on host port 4173.
- Backend CORS allows localhost/127.0.0.1 browser origins on arbitrary ports and
  the Tauri origins `http://tauri.localhost` and `tauri://localhost`.
- The Tauri shell loads the built frontend and has no backend sidecar or
  lifecycle supervision. The backend must already be running independently.
- Existing verification includes backend bootstrap/CORS tests and a Playwright
  flow that connects, reloads, opens Settings, and asserts persistence of the
  endpoint. There are no focused onboarding-page or runtime-provider tests,
  and the HTTP client tests do not yet specify the bootstrap validation/error
  contract.

These findings also expose the main completion gap: a saved origin is trusted
on the next launch without a startup handshake. A backend outage therefore
appears later as ordinary page/query failures rather than as a recoverable
connection state.

## Product contract and user flow

### Origin definition

The field accepts a **backend origin**, not an API URL. The canonical stored
value is an absolute `http://` or `https://` URL with:

- a hostname;
- an optional numeric port;
- no username, password, query, or fragment; and
- no path other than an optional `/api` suffix accepted for backwards-friendly
  input and removed before storage.

Whitespace and trailing slashes are removed. The UI always displays the
canonical origin after a successful connection. Local HTTP origins are the
primary development path. HTTPS is recommended for non-local backends; the
client does not assume that every reachable backend is localhost.

### First launch

1. In HTTP mode, if no origin is stored, show Backend Setup before any app
   route. Focus the origin field on first render.
2. Pre-fill the build-time default. Explain that the backend must be running,
   that the value is an origin rather than `/api`, and that the choice is
   stored only in this browser/desktop profile.
3. On Connect, run synchronous client validation first. Do not make a request
   for an empty or malformed value.
4. For a valid value, enter a clearly announced checking state and request
   `GET <canonical-origin>/api/bootstrap` with a bounded timeout.
5. Validate the response shape and API compatibility before saving. On success,
   save the canonical origin atomically, install the HTTP client, rebuild the
   endpoint-keyed query runtime, and render the originally requested route.
6. On failure, remain on onboarding, preserve the user's input, do not write a
   new origin, and expose a specific recovery action: correct the value or
   Retry the probe.

### Subsequent launch

1. Read the stored origin and enter a reconnecting/checking state before
   presenting backend-backed routes.
2. Probe the saved origin using the same bootstrap contract. A successful probe
   enters the app and refreshes runtime bootstrap metadata/capabilities.
3. A failed probe keeps the stored origin available for editing but presents a
   connection recovery screen. The user can Retry, edit and Connect another
   backend, or Clear the saved endpoint. Do not silently replace a stored
   endpoint with the build default.
4. Clearing removes the key, drops endpoint-scoped in-memory state, and returns
   to first-run setup. It does not delete backend data.

### Changing the endpoint in Settings

- Test probes the draft and reports the result without changing the active
  client or persisted origin.
- Save probes first, then atomically replaces the stored origin and active
  client only on success. Until then, the current backend remains active.
- A successful switch resets endpoint-scoped query/cache state and prevents
  data from the old backend being rendered under the new one.
- Clear has the same semantics as first-launch reset and should be visibly
  destructive only to local connection state, not corpus data.

## Connection state, validation, errors, and retry

The runtime should expose an explicit state rather than deriving connection
health only from whether a string exists:

| State | Entry condition | Required UI behavior |
|---|---|---|
| `needs_setup` | No stored origin, or Clear | Show setup form; no backend queries run. |
| `checking` | Connect, Test, or startup probe in flight | Disable duplicate submission, announce “Checking backend…”, retain the draft. |
| `connected` | Bootstrap succeeded and was accepted | Mount the HTTP client and app routes. |
| `invalid_input` | Local URL validation failed | Inline field error, `aria-invalid`, focus the field, no network request. |
| `unreachable` | Timeout, DNS, refused connection, offline, or CORS-like browser failure | Explain that the origin could not be reached; offer Retry and editing; never persist a replacement. |
| `http_error` | Any non-2xx bootstrap response, including an HTML/non-JSON error body | Show status-aware recovery text; preserve the structured backend message only when the response contains the expected error envelope. |
| `incompatible` | A 2xx response whose JSON is missing/malformed, has the wrong product, or has an unsupported API version | Explain that a server was reached but it is not a compatible Hermione backend; offer editing or Retry. |
| `storage_error` | Probe succeeded but local persistence fails | Do not claim the endpoint will survive restart; provide a clear local-storage remediation message and keep the current session decision explicit. |

Error presentation must be stable and actionable. Do not expose a raw
`String(error)` as the product contract, although it may remain in diagnostic
logging. Apply this precedence so each probe has one state: local validation
before any request; transport failure maps to `unreachable`; any non-2xx
response maps to `http_error` regardless of whether its body is JSON; only a
2xx response body is eligible for `incompatible` validation. Use stable codes
such as `invalid_origin`, `network_error`, `bootstrap_http_error`, and
`incompatible_backend` for tests and diagnostics. Retry is user-controlled for
bootstrap; there is no unbounded polling or exponential retry loop on the setup
screen.

Bootstrap acceptance must use this exact v1 contract, matching the current
backend:

- `product_name` must equal the case-sensitive string `"Hermione"`;
- `backend_version` is a non-empty string;
- `api_version` must equal the currently supported exact value
  `"2026-06-16"`;
- `capabilities` must contain boolean `triage`, `handled_state`, `dev_streams`,
  and `graph_viz` fields; and
- `supported_stream_kinds` must be an array whose entries are strings.

The compatibility rule should be a small named function with an explicit
allowlist (currently `{ "2026-06-16" }`) and tests. A wrong product, missing or
wrongly typed required field, or unknown API version is a 2xx
`incompatible_backend` rejection; it must not be treated as a successful
handshake. A future API change must update the allowlist and compatibility
tests deliberately. Feature visibility continues to come from capabilities;
onboarding must not infer connector support merely because an origin responded.

## Persistence and data-boundary assumptions

- Persist exactly one canonical origin under `hermione-backend-origin` per
  browser profile or Tauri webview storage. Do not store credentials, bootstrap
  payloads containing secrets, or backend corpus data in local storage.
- After local validation and successful bootstrap, call
  `localStorage.setItem("hermione-backend-origin", canonicalOrigin)`. Treat a
  return from `setItem` as the storage success; if it throws, enter
  `storage_error`, leave the previous active and persisted origin untouched,
  and do not claim that the new endpoint will survive restart. Only after the
  write succeeds may the provider update the active origin/client and expose
  the connected app. On first setup there is no previous endpoint, so a write
  failure leaves the user in setup rather than creating an in-memory-only
  connection.
- The origin is client-local configuration. It is not shared with the CLI's
  endpoint config, and it is not written to Postgres.
- Switching or clearing must invalidate in-memory endpoint-scoped state before
  the new endpoint's data is shown. Browser reload is the persistence boundary;
  backend shutdown does not erase the setting.
- There is one active endpoint in v1. Multi-profile endpoint management,
  endpoint history, discovery, and import/export are outside this plan.

## Localhost, desktop, and API assumptions

- A normal host browser uses `http://127.0.0.1:5173` or another localhost port
  to reach a host-published API at `http://127.0.0.1:8000`. `localhost` and
  `127.0.0.1` are equivalent only as network destinations, not as literal CORS
  origins; test both forms.
- A browser whose process runs inside a container does not share the host
  browser's loopback namespace: `127.0.0.1` normally means that browser
  container. For that setup, expose the API through a configured host gateway
  such as `host.docker.internal:8000` (with the required host-gateway mapping),
  or put the browser and API on a shared container network and use the API
  service's reachable DNS name such as `http://api:8000`. The built default
  `127.0.0.1` is therefore a host-browser default only; containerized browser
  tests must inject a reachable origin and verify the corresponding CORS and
  network configuration.
- Tauri production webviews use the configured exact Tauri origins. Tauri dev
  may use a localhost origin. Onboarding must behave identically in the shell:
  it cannot start, stop, or repair the backend.
- The desktop user must start the backend independently through the documented
  Docker/manual runtime. Quitting the desktop app must not affect backend
  lifecycle or persisted corpus data.
- Cross-origin browser access depends on backend CORS configuration. A valid
  origin with missing CORS is an unreachable connection from the browser even
  if `curl` works; the error copy should identify this possibility without
  claiming that CORS is always the cause.
- The client always derives `/api` from the origin. No route, setting, or test
  should require users to maintain a full API path.

## Accessibility requirements

- Use a real `<form>` with a `<label htmlFor>` and a stable input id. Enter
  submits the form; button text alone is not the only interaction path.
- Associate help and error text with the input through `aria-describedby`.
  Apply `aria-invalid="true"` for field validation failures.
- Expose checking and successful connection announcements through a polite
  live region/status. Expose actionable failures through an alert region, with
  concise text and no color-only meaning.
- On validation or probe failure, move focus to the field or error summary in a
  predictable way. On success, move focus to the first meaningful app heading
  after the route changes where the router permits it.
- Keep controls keyboard reachable with visible focus styles. Disabled buttons
  must not be the only way to communicate that a request is in flight; retain
  the live “Checking…” status and honor reduced-motion preferences.
- Settings Test, Save, and Clear need distinct accessible names and status/error
  announcements. The current Settings input should receive the same label,
  description, validation, and focus treatment as first-run onboarding.
- The layout must remain usable at the Tauri minimum window (960×700), narrow
  browser widths, zoomed text, and keyboard-only navigation.

## Non-goals

- Starting or supervising Postgres, the API, a worker, Ollama, Docker, or a
  Tauri sidecar from the frontend.
- Backend discovery, automatic localhost scanning, health dashboards, or
  multi-instance launcher behavior. The old launcher proposal is superseded.
- Authentication, credential storage, account selection, secret rotation, or
  embedding API keys in the URL/local storage.
- A new backend persistence table or migration for onboarding.
- Automatic HTTP-to-HTTPS upgrades, proxy configuration, or an API gateway.
- Supporting arbitrary API path prefixes or silently accepting an unrelated
  JSON service as Hermione. The optional trailing `/api` compatibility input is
  normalized only at the client boundary.
- Sharing endpoint state with CLI configuration or implementing a remote
  deployment/discovery UX beyond documenting the CORS and origin contract.

## Acceptance criteria

### User behavior

- [ ] Fresh HTTP-mode browser and Tauri launches show onboarding when no origin
  is stored; mock mode still bypasses it.
- [ ] A valid local origin connects after a successful bootstrap and survives a
  reload. The stored value is canonical and contains no `/api` suffix.
- [ ] A valid HTTPS remote origin can connect when its backend is reachable and
  CORS permits the client origin.
- [ ] Malformed, empty, credential-bearing, query-bearing, fragment-bearing,
  and unsupported-scheme inputs fail locally without a network request.
- [ ] A refused connection/timeout/CORS-like failure maps to `unreachable`, any
  non-2xx response (including an HTML 404/500) maps to `http_error`, and only a
  malformed or wrong 2xx bootstrap maps to `incompatible_backend`; each has
  distinct actionable Retry or edit recovery.
- [ ] Failed replacement never overwrites the active/persisted backend.
- [ ] A saved but unavailable backend is rechecked at startup and leads to a
  reconnect screen rather than a broken app shell with cascading query errors.
- [ ] Test does not persist; Save persists only after a successful probe; Clear
  returns to setup and does not delete backend data.
- [ ] In mock mode, Settings shows the mock runtime as read-only: endpoint
  input and Test/Save/Clear controls cannot probe, mutate the active runtime,
  or write `hermione-backend-origin`.
- [ ] Switching endpoints rebuilds the runtime client/cache boundary and shows
  no data from the previous backend.

### Contract and quality

- [ ] Bootstrap response validation and API compatibility are explicit,
  versioned, and unit tested.
- [ ] Web and desktop use the same onboarding component/runtime behavior; no
  frontend path starts or stops the backend.
- [ ] The form, live status, errors, focus behavior, and Settings controls meet
  the accessibility requirements above.
- [ ] Focused web tests, web lint/build, relevant backend CORS/bootstrap tests,
  and the real-stack Playwright flow pass.
- [ ] Documentation used by the flow consistently describes the backend origin,
  host-published localhost API, CORS requirements, and sidecar-free desktop
  runtime. Do not update roadmap status as part of this feature unless a later
  implementation explicitly asks for it.

## Browser and manual validation

Run the focused checks from the repository's documented toolchain:

```sh
cd web
npm test -- --run src/data/runtime-context.test.ts src/data/runtime.test.tsx src/pages/BackendOnboardingPage.test.tsx src/pages/SettingsPage.test.tsx
npm run lint
npm run build
cd ..
task test -- tests/test_api.py tests/test_api_app_factory.py
task e2e
```

The exact focused test filenames may be introduced by the implementation
sequence below. Manual validation should cover:

1. `task backend:up` plus `task web:dev`; connect with both
   `http://127.0.0.1:8000` and `http://localhost:8000`, reload, and confirm the
   app does not ask again.
2. Enter a trailing slash and optional `/api`, malformed URL, unsupported
   scheme, credentials, query, and fragment. Confirm canonicalization or local
   validation as specified, with no unnecessary request for invalid input.
3. Stop the API after saving, reload the web client, confirm the reconnect state,
   restore the API, Retry, and confirm recovery without clearing the origin.
4. In Settings, Test a second endpoint without changing the active data, then
   Save a working second endpoint and verify endpoint cache isolation; test a
   failed Save and confirm the first backend remains active.
5. Run the same first-launch, reload, outage, and Clear flows in `task
   desktop:dev` with the independently running backend. Confirm that quitting
   the desktop shell leaves the backend running.
6. Use keyboard-only navigation, screen-zoom/reflow, and a reduced-motion
   preference. Verify label association, focus visibility, error/status
   announcements, and that errors are not conveyed by color alone.

## Sequenced TDD implementation tasks

Each phase starts with a failing test, implements the smallest behavior that
makes it pass, then refactors shared runtime/UI logic before moving on.

### 1. Specify the origin and bootstrap contracts

- Add pure web tests for canonicalization and validation: whitespace, slash,
  optional `/api`, schemes, hostname, port, credentials, query, fragment, and
  path rejection.
- Add bootstrap payload tests for required fields, malformed/non-JSON bodies,
  unsupported API versions, and accepted capability shapes.
- Add HTTP-client tests for the exact `/api/bootstrap` URL, timeout/abort
  behavior, structured HTTP errors, and normalized origins.
- Implement named pure functions and typed error codes used by both onboarding
  and Settings. Keep URL policy independent of React rendering. Test the exact
  v1 acceptance tuple (`product_name === "Hermione"`,
  `api_version === "2026-06-16"`, required capability booleans, and string
  stream-kind entries) plus rejection of unrelated 2xx JSON.

### 2. Make runtime connection state explicit

- Add provider tests for fresh setup, successful save, failed save preserving
  old state, Test-without-persist, Clear, startup revalidation, and storage
  failure. Assert that `setItem` occurs before active runtime/client state is
  updated and that a throwing `setItem` preserves the old state.
- Implement a small runtime state machine or equivalent provider state. Startup
  must probe a stored endpoint before treating the app as connected; mock mode
  remains deterministic and does not probe.
- Ensure endpoint changes cancel/retire old query state, replace the active
  `DataClient` only after success, and preserve the old client during a failed
  Settings replacement.

### 3. Complete the onboarding form accessibly

- Add component tests using the repository's existing React DOM test style for
  initial focus, Enter submission, disabled checking state, no-request local
  validation, error announcements, retry, and successful handoff.
- Convert the interaction to a real form with stable label/description/error
  associations, status and alert regions, and predictable focus management.
- Replace raw exception display with the typed user-facing error mapping while
  retaining diagnostics for developers.

### 4. Align Settings with the same contract

- Add Settings tests for Test, Save, Clear, successful canonical display,
  failed replacement preservation, and endpoint-switch cache reset.
- Reuse the runtime validation/error/status primitives rather than maintaining
  a second endpoint policy in Settings.
- Make Settings explicitly read-only in mock mode: show that the mock client is
  active, disable the endpoint input and Test/Save/Clear controls, and test that
  no probe or local-storage write occurs.

### 5. Prove backend/runtime integration

- Extend backend tests for bootstrap response compatibility and the configured
  localhost/Tauri CORS matrix; include both `localhost` and `127.0.0.1` ports.
- Extend the Playwright flow with fresh setup failure/retry, saved-endpoint
  startup outage/recovery, invalid input, Test-vs-Save, failed replacement, and
  Clear.
- Run focused web tests, backend tests, lint, build, and the real-stack E2E
  suite. Capture a screenshot or trace only for failures that need diagnosis.

### 6. Validate desktop and update runtime documentation

- Run the Tauri dev smoke flow against an independently started backend and
  verify no backend process is spawned by the shell.
- Reconcile the backend deployment/API/runtime docs with the implemented
  origin, CORS, bootstrap, and recovery contract. Keep roadmap/history status
  unchanged unless separately requested.
- Complete the manual accessibility and narrow-window matrix, then mark this
  plan complete only after the acceptance checklist is evidenced by tests or
  recorded manual results.
