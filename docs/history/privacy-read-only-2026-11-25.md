# Privacy read-only integration — 2026-11-25

Implemented source setup/UI, encrypted credentials and atomic first-poll queueing,
GET-only bounded provider acquisition, generic versioned observations, mutable
transaction documents, ordinary worker/Activity integration and visible history
coverage. Shared understanding remains generic; no financial matching or
automatic confirmation is enabled. See [the guide](../guides/privacy-source.md).

The provider contract was checked against official Privacy cards, transaction
and authentication documentation. Lucid's small client was read as historical
context, without reading its database, runtime, credentials or configuration.
No provider was called with a real key. No model was downloaded or loaded.

Validation uses an independently named, loopback-only tmpfs Postgres container
`hermione-privacy-test-20261125` and databases `hermione_privacy_test` and
`hermione_privacy_migration_test`. The walkthrough stack and private data were
not used. Provider HTTP and model inference are fixtures; the SQL database,
native queue, worker dispatch, documents and Activity are real.

Evidence:

- New lifecycle tests cover validation refusal and rollback, encrypted DB versus
  safe API/job payloads, provider host/path/method allowlisting, bounded responses,
  pagination, exact amount roles, masked-card allowlisting, same-document updates,
  idempotent replay, source-fact/document crash boundaries, rate limits, selected
  history continuation, native initial-job consumption and Activity outcomes.
- Generic source-policy checks cover ingestion and hosted Ask/chat refusal,
  including previously stored chat context. No financial branch is added to
  classification, extraction, summaries or association services.
- Fresh and repeated Alembic upgrade, downgrade to `a3c6d9e2f5b8`, and re-upgrade
  passed in the separate migration fixture. New head: `b4d7e1f8a2c5`. A real
  Privacy enum insert passed; downgrade with an active Privacy source refused
  before changing the head or observation table, as intended.
- Initial focused suite: 34 passed; connector/API/understanding selection:
  191 passed. Later policy/lifecycle/query/chat selection: 104 passed.
- An initial full backend run passed 1099 with four skips and found one incorrect
  new Activity assertion (expected a successful `poll` rather than the actual
  successful `result`). Corrected to assert running poll plus terminal outcome;
  final full backend suite: **1105 passed, four opt-in model tests skipped**, one
  existing warning, in 50.13 seconds. All 40 Privacy/source-policy tests are
  included. No tests contacted a real financial provider or inference service.
- Frontend: 267 tests across 48 files passed; TypeScript passed; lint passed with
  the two existing warnings. Production web build passed with the existing bundle
  size warning and Vite's future-config warning.
- Orca fixture preview at `127.0.0.1:42731`: real setup form, password masking,
  selected history date, pending state and **Privacy: Sync queued** after fixture
  submission; no relevant browser errors. Desktop and 390×844 captures inspected.

Remaining acceptance: deployment/install and an explicitly selected live-account
history using a key entered through source setup. Current checked provider
documentation did not establish a supported Privacy sandbox endpoint, so none
is advertised. Real account coverage, production inference throughput, key
rotation UI, Teller, financial totals and cross-source matching are not claimed.

All fixture services, browser tabs and disposable databases were removed after
verification. Existing walkthrough containers, installed app and private data
were left running unchanged. The production web build is ready; no installed
app/backend restart, provider connection, GitHub push or publication was performed.
