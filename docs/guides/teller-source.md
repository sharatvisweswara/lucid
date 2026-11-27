# Teller read-only source

**Provider availability:** customers reproduced a July 9, 2026 email withdrawing
Teller's API product in the [official repository's issue tracker](https://github.com/tellerhq/examples/issues/6)
and on [Hacker News](https://news.ycombinator.com/item?id=48841633). This was found
after local implementation/installation. Treat this adapter as an unavailable
experimental integration, not a supported way to connect real accounts. The
2026-11-26 [Plaid Sandbox spike](../history/plaid-sandbox-spike-2026-11-26.md)
evaluates a replacement; real-bank Trial setup is deferred pending public naming.

Teller uses Lucid's ordinary source setup, encrypted-secret store, native poll
queue, Activity journal and generic document-understanding pipeline. Its client,
browser handoff, account fields and sign mapping are adapted from Lucid Archive's Teller
integration. There is no Lucid Archive runtime/database dependency or new finance engine.

## Backend application setup

Teller requires an application registration. Real-account development/production
requests also require its matching client certificate/private key. These remain
on the backend; neither is embedded in the desktop app or returned by the API.
Enrollment tokens use the existing encrypted Postgres secret store, with the
shared `LUCID_ENCRYPTION_KEY`, exactly like the other source credentials.

Configure API and worker identically in the private operator file:

```dotenv
TELLER_APPLICATION_ID=app_your_application
TELLER_ENVIRONMENT=development
TELLER_CERT_PATH=/run/lucid/teller/certificate.pem
TELLER_KEY_PATH=/run/lucid/teller/private-key.pem
TELLER_ACCOUNTS_PER_POLL=2
```

For a source-free Compose installation, the bundle includes
`teller.compose.example.yaml`. Copy it to `compose.teller.yaml` beside
`compose.yaml` and set `TELLER_CERT_DIRECTORY` to an existing private absolute
host directory containing the PEM files. The lifecycle wrapper merges this
optional override only when it exists, and mounts the directory read-only in
API/worker/migration services. The regular installation needs no extra mount
when Teller is unused. Never bake keys into an image, commit them, paste them
into chat or silently copy them from Lucid Archive.

Use an application/certificate reuse decision before enrolling against real
accounts. Reusing Lucid Archive code does not itself grant access to its configuration,
client keys or enrollment tokens. Lucid creates its own encrypted connection;
no Lucid Archive account or ledger is changed. No certificate or enrollment credential
was copied during implementation.

Application settings default to `development`; the widget and stored source keep
that environment explicit. `sandbox` supports fixture enrollments without a
client certificate; provided certificates are still checked. Development and
production require a readable, current, matching certificate/key pair. Library
startup remains independent of optional Teller setup.
See Teller's official [authentication](https://teller.io/docs/api/authentication/)
and [Connect](https://teller.io/docs/guides/connect/) documentation.

## Connect in the app

Open **New Entry → Teller**, choose a history start date (initially 30 days ago),
then **Connect a bank → Continue in browser**. Teller handles bank login and MFA
in the external browser. Its script is loaded only on the isolated connection
page, not in the Lucid reader or Tauri webview.

Return to Lucid, choose the accounts and select **Start sync**. Transaction
access for those accounts is checked before encrypted persistence and the first
native poll commit atomically. Accounts discovered later are not automatically
added to the selected scope. Accounts without the transaction capability or
closed accounts cannot be selected.

The connection page is adapted from Lucid Archive's one-use capability handoff. A
256-bit capability travels in the URL fragment, is removed from browser history
before loading the widget, and expires after five minutes. The API process owns
at most 32 transient attempts; restarting it expires unfinished setup. The token
is encrypted while waiting for account selection and is never exposed to the
desktop app or setup-status responses. Callbacks are consumed before network
work; duplicate callbacks, expired attempts and mismatched enrollments are
rejected. Completion without account selection does not create a source.

Choose an existing bank under **Bank connection → Reconnect** after it needs
fresh authentication. Teller's enrollment-repair mode restores that exact
enrollment. Activation keeps its stream/document identities and rotates the
encrypted secret atomically; a changed bank/enrollment cannot replace it.

Initial connection, reconnect or scope changes require explicit interaction.
This integration provides no payment, payee, account-number/details, card-control
or money-transfer action. Its provider client permits only GET accounts,
selected-account transactions and balances at `https://api.teller.io`; it does
not follow redirects or provider-supplied URLs.

## Sync and source facts

Each five-minute poll processes at most `TELLER_ACCOUNTS_PER_POLL` selected
accounts, one 10-transaction page per account, sequentially. HTTP bodies are
capped at 1 MiB, each HTTP call at 20 seconds, and a whole poll at 600 seconds.
Selected history is scanned with an inclusive frozen date window and Teller's
backward `from_id` cursor. Successful account/page checkpoints persist only
after their items finish. Unchanged items replay cheaply. Full selected-history
rescans capture updates to older pending/posted transactions; a newest-seen-ID
shortcut from Lucid Archive is not used. Large histories complete over several polls.
The API's pagination is not an atomic snapshot.

Per-account checkpoints/errors and last checked dates are visible in source
progress. Ledger and available balances remain distinct decimal values, with
their check time; neither is calculated from incomplete history. A balance
failure does not prevent transaction capture. Partial account failures retain
healthy progress and do not disable healthy scopes; provider-wide failures use
the ordinary failure policy. Authentication refusal disables the source until
reconnected; rate limits preserve progress and apply bounded backoff.

Accounts, balances and transaction changes append to the shared
`source_observations` journal. Identifiers are scoped by source/environment and
account. One transaction document keeps its ID through updates. A pending item
that posts with a different provider ID stays distinct and unresolved; it is not
merged with a similar amount/date, and missing items are not silently deleted.
Official contracts: [accounts](https://teller.io/docs/api/accounts/),
[transactions](https://teller.io/docs/api/account/transactions/),
[balances](https://teller.io/docs/api/account/balances/).

Transaction amounts are already signed decimal strings, not Privacy cents.
The original provider value is retained. Lucid Archive's account-holder convention is
applied explicitly: depository signs are retained; credit/loan signs are flipped;
unrecognized account types keep direction unknown. A positive number does not
automatically mean income. Typed provider facts, source dates, pending/posted
status and account context remain separate from any model-generated explanation.

The adapter passes a deterministic document projection, typed decimal money and
the original transaction description into `AcquiredContent`. Original bank text
can be classified and extracted by the same registered classes as email or other
documents; an empty extraction is valid. Raw account/enrollment/transaction IDs,
credentials and full account-number details are not in model text. Balance
snapshots remain structured source facts rather than extra transaction documents.
The generic local-only processing policy and Finance monetary validation apply.
No model, classification cutoff, context size or shared finance-specific branch
is introduced.

## Limits and recovery

If the browser says **Could not load Teller**, the external Connect script did
not load; bank sign-in/token validation has not started. Check the documented
`https://cdn.teller.io/connect/connect.js` and its DNS/TLS/network availability.
On 2026-11-26 its public DNS returned a CloudFront alias without an IP address,
blocking enrollment on this installation. Do not replace it with an unverified
mirror or disable TLS. Once reachable, start a fresh connection from Lucid:
the setup expires after five minutes and the one-use capability is removed from
the browser URL, so reloading the bare enrollment URL cannot restart setup.

This is ingestion and source inspection. Teller ↔ Privacy ↔ email association,
transfer pairing, duplicate-account resolution and consolidated totals are
separate review-first work. The existing association cohort is not widened.
Fresh provider/selected-account acceptance requires the user's bank enrollment;
generated TLS fixtures and deterministic tests do not claim a real bank was tested.

Database backups include observations, documents and encrypted tokens. Keep the
matching Teller application certificate/key recoverable separately and restore
the optional private mount before source polling. The generic backup utility
does not automatically collect external certificate directories. Source deletion
uses the existing behavior: remove its secret/observations, retain unlinked
documents with their local-only restriction. No remote enrollment is revoked by
the read-only client. Certificate rotation/recovery and full real-provider restore
acceptance remain operator work.
