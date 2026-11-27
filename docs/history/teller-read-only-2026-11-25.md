# Teller read-only integration — 2026-11-25

Implemented on `codex/teller-read-only` from `59ea163`, subsequently merged into
local `main`. No remote push or publication. Installed after explicit user
authorization on 2026-11-26; see the installation record below.

## Scope and reuse

Read Lucid Archive's Teller client, poller, account mapping and bounded external-browser
handoff source. Adapted those patterns to Lucid's encrypted Postgres secrets,
native queue, stream locks, observations, Activity and generic `AcquiredContent`
pipeline. No Lucid Archive runtime dependency, database/keychain access or actual
credential/configuration read/copy. No real Teller/bank requests or inference.

The provider client permits only bounded fixed-host GET accounts, transactions
and balances, with verified TLS/client certificates and no redirects. Bank login
is isolated in the external Teller Connect page. Explicit account selection and
validated encrypted persistence commit with the native first poll. Reconnect
keeps the same enrollment/source identity and atomically rotates its token.

Account/balance/transaction versions reuse the generic observation journal.
Only transactions become documents. Original descriptions remain model input;
structured decimal money and provider status remain authoritative. Teller values
are already major-unit decimals; Lucid Archive's explicit depository/credit/loan sign
mapping is retained with the original provider amount, and unfamiliar account
types have unknown direction. Local-only policy applies throughout the shared
pipeline. No shared financial orchestrator branch, association-cohort expansion,
automatic fuzzy confirmation, transfer pairing or consolidated-total feature.

Bounded round-robin account scans persist individual backward-page checkpoints
only after their items finish. Full selected-history rescans catch mutable
pending/posted records. Same provider ID updates its document; replacement IDs
remain separate. Partial account/balance failures preserve healthy progress and
do not disable healthy scopes. Authentication refusal requires reconnect; rate
limits back off. New discovered accounts never silently expand selection.

## Validation

All database checks used the task-owned tmpfs pgvector container
`hermione-teller-test-20261125`, label `hermione.fixture=teller-20261125`, dynamic
loopback port 38613. Tests did not touch the walkthrough database or sources.

- Full backend: `TEST_DATABASE_URL=postgresql+psycopg://hermione:hermione@127.0.0.1:38613/hermione_teller_test PYTHONPATH=src .venv/bin/python -m pytest -q`
  — **1,162 passed, 4 opt-in skips**, 57.18 seconds. The final institution-shape
  and reconnect-profile guard tightening was followed by the focused rerun below.
- Final Teller suite: same environment, `pytest tests/test_teller_stream.py tests/test_teller_tls.py -q`
  — **36 passed**, 8.03 seconds. Covers encrypted capability/token handling,
  expiry/cancel/replay, selected scopes, atomic queue rollback, real native-worker
  dispatch, mutable records, exact money/signs, pagination/checkpoints, partial
  failures through six polls, policy refusal, and a real loopback TLS server
  requiring a generated client certificate. Server-only truststore fixture uses
  its underlying SSL context; client verification remains enabled.
- Fresh/repeated relational and native-queue migrations passed. Upgrade to
  `c5e8f2a9b3d6`, downgrade to `b4d7e1f8a2c5` with no Teller sources and re-upgrade
  passed in `hermione_teller_migration_test`.
- Frontend: `npm --prefix web test` — **271 tests / 49 files passed**;
  TypeScript passed; lint had zero errors and two existing warnings.
- Source/tests/deploy Ruff, shellcheck and whitespace checks passed.
  `sh deploy/verify-cold-install.sh` passed, retaining cold-pull and immutable
  image/platform behavior. Optional read-only certificate mount is packaged
  as an example; unused installations need no new mount. Synthetic install
  packaging verified unchanged guide/override bytes, every payload checksum,
  no live operator file and read-only/non-creating certificate mounts in
  API/worker/migrate after Compose resolution.
- Orca browser: real isolated API/DB with fake provider reads and a test-only
  callback; no external Teller script loaded. New Entry → Teller → fixture
  callback → Checking only → Start sync showed **Sync queued**. SQL confirmed
  only `acc_fixture1`, an encrypted secret reference, and native job arguments
  containing only `stream_id`. Desktop and 390×844 selection screenshots were
  inspected; browser console was empty. Fixture worker stayed off; the real
  native-worker test separately exercised processing.
- `PATH="$PWD/.venv/bin:$PATH" npm --prefix web run tauri:build` passed. The
  resulting `src-tauri/target/release/bundle/macos/Hermione.app` was signed locally
  and passed `codesign --verify --deep --strict`. Derived icon drift was restored
  in source. No dependencies or lock files changed.

Prepared from committed implementation `5c6c161`, without changing running
containers:

| Local image | SHA-256 image ID |
|---|---|
| `localhost/hermione-teller-backend:5c6c161` | `88442be803842af658871c57cf11a330349175608c7ef5cf048c78d408d79486` |
| `localhost/hermione-teller-web:5c6c161` | `d2d8b0904da9057168ccb8a5e67483beb3e9399953abaef32c378001d76900ad` |

These linux/arm64 local images refresh source/migrations over the existing
`hermione-privacy-money-backend:5ee25e5` runtime and built static assets over
`hermione-privacy-web:66fcd97`. This was a source refresh, not another dependency
installation or published release build. No pull, bank connection or credential
mount occurred. Network-disabled backend smoke verified routes, source kind,
migration head and safely unconfigured Teller startup; web `nginx -t` passed.
The native app is built and signed. The preview tab, two fixture servers and
verified task-owned tmpfs database container were removed after checks; existing
walkthrough services were left running.

## Original activation gate (resolved by the installation below)

Before reading/copying live configuration, choose whether Lucid should reuse
Lucid Archive's Teller application and matching mTLS certificate/key, with independent
Lucid enrollments/encrypted tokens, or use a separately configured application.
This is an actual configuration choice: the certificate must match the app.
No user needs to paste a key into chat.

After that choice: configure the private read-only mount, install/restart the
verified app/backend, and let the user complete Teller Connect and select accounts
and history. Live institution/product eligibility, real bank authorization,
runtime certificates, sync/reconnect and real-provider restore remain untested.
The certificate directory is outside generic database backups and must be
recovered separately. The handoff is Lucid Archive's bounded capability pattern, not
an implementation of Teller signed-nonce verification or public multiuser auth.

See [operator guide](../guides/teller-source.md) and the still-active
[finance integration plan](../plans/finance-sources-and-reconciliation.md).

## Authorized installation — 2026-11-26

The user chose reuse of Lucid Archive's application/certificate and **development mode
for real bank accounts**, then explicitly requested configuration, update and
restart. The implementation read only Lucid Archive's relevant application/certificate
settings, not its enrollment tokens, ledger or keychain. The matching PEM pair
is current through 2029-04-21; copied into Lucid's private server-side
directory (0700; files 0600) and mounted read-only. Lucid Archive's files/settings were
left unchanged. Existing Lucid secrets and unrelated operator/release settings
were verified unchanged. Private rollback copies of configuration and the prior
app were retained outside Git.

The idle worker stopped gracefully. The installed wrapper/optional override now
load the prepared `5c6c161` backend/web images listed above. Migration reached
`c5e8f2a9b3d6`; API/worker/web restarted with the existing Postgres and parser
volumes. Container-side certificate/key loading passed before startup and in
the restarted worker; API and worker mounts both report read-write false.
Liveness, readiness, bootstrap, Teller configuration and web all returned 200;
Teller config reports configured true. No Teller/bank request or enrollment was
performed during installation.

The verified signed native app replaced the installed bundle after the previous
process exited. Initial relaunch was blocked by the locked screen. After the user
woke the Mac, the updated app launched successfully in the background (PID
81194). Native accessibility checks verified New Entry → Teller with an enabled
Connect a bank button and the history-date selector. Backend readiness and
Teller configuration still returned 200/configured true. The app was left on
that setup screen; no bank authorization was started. The user still needs to
complete bank authorization and explicitly select accounts/history. This closes
installation/relaunch, not real-provider enrollment or sync acceptance.

## Enrollment loader blocked — 2026-11-26

The user's first bank-connection attempt displayed "Could not load Teller".
This is the external script load-error branch, before TellerConnect setup or
the bank/token callback. Teller's current official Connect guide still specifies
`https://cdn.teller.io/connect/connect.js`, which is exactly the configured URL.

Bounded credential-free checks found `curl` cannot resolve `cdn.teller.io`.
The Mac resolver, Cloudflare 1.1.1.1, Google 8.8.8.8 and Google's DNS-over-HTTPS
answer all point to `d8in2sxmevsqc.cloudfront.net` without an A address; the AAAA
lookup also has no address. Google's HTTPS response has DNS status NOERROR,
the CNAME and CloudFront SOA, not an address. This is observed public DNS
unavailability, not proof of a published outage or a permanent service shutdown.
The main Teller website loads; its `/connect/connect.js` returns 404 and is not
a verified replacement. No DNS settings, hosts overrides, certificate checks,
environments or script-provider fallback were changed.

Live enrollment remains externally blocked until the documented script becomes
reachable or Teller documents a working replacement. No bank token was sent in
these checks. When available, start a fresh connection from Lucid; the
five-minute capability is removed from the browser URL and a bare-page refresh
cannot recreate it. Backend/application installation remains healthy, but this
does not close the real-provider acceptance gate.
