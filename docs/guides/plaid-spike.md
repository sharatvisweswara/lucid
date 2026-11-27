# Isolated Plaid connection spike

This is an experiment under `scripts/plaid_spike/`, not a Lucid source
integration. It imports no Lucid services, uses no database, invokes no
models and does not change the running app/backend. Existing `httpx`,
`cryptography` and `python-dotenv` dependencies are sufficient.

For the application connector, use the [Plaid source guide](plaid-source.md). These instructions describe the historical standalone Sandbox experiment. The user created a Plaid account and
provided Sandbox keys on 2026-11-26. They deferred the free Trial application
until a new public project name/repository is ready. Do not publish the current
private repository, rename the app or connect real banks as part of this spike.

## Credentials and launch

Save these in the existing ignored project `.env`, never in chat or source:

```dotenv
PLAID_CLIENT_ID=your_dashboard_client_id
PLAID_SANDBOX_SECRET=your_sandbox_secret
```

From the repository root:

```sh
.venv/bin/python scripts/plaid_spike/spike.py check
.venv/bin/python scripts/plaid_spike/spike.py serve
```

`check` verifies the real CDN script and authenticated API. Before any Item
exists it creates/reuses a short-lived Link token, not a bank connection. `serve`
binds only `127.0.0.1:43331`; open the full local URL it prints, including the
fragment. The page removes that fragment before loading Plaid. Reopening the
bare address cannot recover the browser capability; use the printed URL.

Choose **Connect one bank**, skip phone-number saving, find **First Platypus
Bank** and select its OAuth variant. This is a fictional Sandbox institution.
Use its displayed fake credentials and MFA code. Authorize Checking only, leave
account/routing-number permissions unchecked, finish without saving a phone
profile, then select the returned account in the spike and read it.

Repeated reads use the saved Item and cursor. Do not reconnect to refresh.
Stop the server before using another CLI command with the same state directory;
an exclusive process lock prevents concurrent writers.

```sh
.venv/bin/python scripts/plaid_spike/spike.py status
.venv/bin/python scripts/plaid_spike/spike.py sandbox-smoke
```

`status` is an offline count/status read with no token/transaction output.
`sandbox-smoke` reuses an existing connection; if none exists it creates a fake
Sandbox Item directly and selects a depository account. It cannot run in
Production. The browser OAuth test is separate evidence from that direct API
shortcut.

## Boundaries

- One Item and one selected account; a changed selection requires a new,
  deliberately isolated experiment. No reset/delete/create-another UI.
- Request only Transactions and 30 days of history. `/accounts/get` balances
  may be cached; do not claim a live balance check.
- Per-account `/transactions/sync` options maintain that account's own cursor.
  Stage an entire bounded batch before persisting. On pagination mutation,
  restart once from the original cursor; other failures preserve the last
  complete checkpoint. Limits: 100 updates/page, ten pages, 100-second batch
  deadline checked between requests, 20-second HTTP timeout and 2 MiB bodies.
- Parse numeric JSON using Decimal. Plaid positive values mean outflow; keep
  the original value and explicit account-holder signed value, exact currency,
  provider date, authorization date, original description and merchant separately.
- Keep modified versions and removed tombstones. A provider's
  `pending_transaction_id` is lineage evidence; no fuzzy transaction merging or
  cross-document confirmation occurs.
- An ambiguous one-use token exchange is persisted as uncertain and refuses
  further Item creation. Investigate it before any manual reset, especially
  with the Trial's cumulative Item cap. Tokens are persisted before subsequent
  account requests, so an account-read error does not lose a successful exchange.
- Fixed allowlisted Plaid endpoints only. No transfers, Auth/account-number
  reads, paid refresh, Item removal, webhooks or external model calls.

State is Fernet-encrypted outside Git at
`~/Library/Application Support/Lucid/Spikes/Plaid/`, with directory 0700 and
files 0600. Its separate local key is not Lucid's production encryption key.
Keep that whole directory private; encryption does not protect against someone
who can read both its key and ciphertext. It is outside Lucid database backups.
The local page requires a process-specific capability and validates Host/Origin;
there is no public listener or permissive CORS. Logs omit request details.

## Later real-bank phase

The dormant `--environment production --trial-approved` path requires a separate
`PLAID_PRODUCTION_SECRET`; it was not used in this spike. The flag records an
operator confirmation, not an API-verified billing entitlement. First resolve
the user-reported public GitHub/project-name requirement, then confirm the free
Trial and institution/product access in the dashboard. One new Item can consume
one of ten cumulative slots; deleting it does not replenish the allowance.
Do not activate a paid plan or publish anything implicitly.

Browser Sandbox success does not certify real-bank OAuth, institution coverage,
history quality, rate limits, consent expiration or Tauri support. Plaid has
deprecated generic embedded Webview integrations; an entirely in-app macOS flow
needs separate validation. Keep setup/account selection/status in Lucid where
possible, with a supported bank-authentication handoff when required.

Official references: [Link Web](https://plaid.com/docs/link/web/),
[Transactions API](https://plaid.com/docs/api/products/transactions/),
[Trial plan](https://plaid.com/docs/account/billing/#trial-plans),
[OAuth](https://plaid.com/docs/link/oauth/),
[Webview limitations](https://plaid.com/docs/link/webview/).
