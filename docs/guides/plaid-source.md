# Connecting a bank with Plaid

Lucid imports transactions from accounts you select. Plaid Link opens in your browser for bank consent. The Lucid server handles the token exchange, and the API and worker share the existing encrypted credential store. Your bank password stays in the bank or Plaid flow.

## Configure the server

In the source-free installation, set these values in the private `operator.env`. In a source checkout, use the private settings file selected by `LUCID_ENV_FILE`. The web build and desktop package need no provider credentials. Keep the existing `LUCID_ENCRYPTION_KEY` with your database backups.

| Setting | Value |
| --- | --- |
| `LUCID_PLAID_ENVIRONMENT` | `sandbox` for simulated institutions (default), or `production` for a separately authorized real-bank connection. |
| `LUCID_PLAID_CLIENT_ID` | Your Plaid application's client ID. |
| `LUCID_PLAID_SECRET` | The server secret for that environment. |
| `LUCID_PLAID_REDIRECT_URI` | Optional registered HTTPS URL for an OAuth institution. It must return to the same browser origin and path `/api/streams/plaid/browser/enroll`. |

Use the same settings for API and worker. Recreate both services with the updated environment using your deployment's lifecycle procedure. Keep an installation in maintenance mode on its existing maintenance procedure. The library can start and serve existing content with the Plaid credentials empty.

Plaid Sandbox credentials from the standalone spike use different setting names. Obtain current credentials for your application and environment. A configured status confirms local settings are present. Bank access and product entitlement are confirmed during connection.

## Connect or reconnect

1. Open **New Entry → Plaid** and start a bank connection. Continue in your system browser. Use a fictional institution for Sandbox.
2. Complete Link and any bank authentication. Return to Lucid to select between one and twenty eligible depository, credit or loan accounts, then start sync. Lucid requests 90 days of US Transactions history. Availability depends on the institution and the Item's sync status.
3. Inspect the stream's sync progress and account balances. A balance can reflect cached account data. The regular poll interval is four hours. Repeat sync reads transaction changes using saved cursors.
4. Use **Reconnect** on the original stream after the institution requests login again. This repairs the existing connection. The handoff expires after 30 minutes. If an attempt expires, start a fresh attempt from Lucid.

Deleting a stream disconnects it locally and removes its stored credential. To revoke upstream access, use Plaid Portal or your bank's connected-app controls. Paid Production Transactions billing can continue until you revoke upstream access, including when you cancel setup after authorizing the bank. If Plaid cannot confirm an exchange, check Plaid Portal and your Plaid Dashboard before creating another Item. Keep the historical source if you want its stream-level activity and observations. [Plaid Item removal and billing](https://plaid.com/docs/api/items/#itemremove)

If Plaid reports that the Item was removed, open **New Entry → Plaid**, choose **Connect another bank** and grant fresh access. An institution asking for a new login on an existing Item uses **Reconnect**.

For OAuth institutions, first arrange a trusted HTTPS origin that your browser can reach and register the exact redirect URI with Plaid. Lucid's default loopback HTTP deployment does not provide this HTTPS endpoint. Keep the API private. The deployment guide covers loopback access and SSH forwarding.

## Reading source data

Sync tracks transaction additions, changes and removals on selected accounts. Lucid preserves provider amounts and derives the account-holder amount by reversing Plaid's sign. Currency, original description, merchant enrichment and pending-to-posted lineage remain distinct. The existing document pipeline handles search and local-only processing. Cross-source matching has its own review workflow.

A former Teller stream remains a historical source. The upgrade disables its polling, removes its dedicated enrollment token and preserves the stored library. Earlier private backups retain the original encrypted state. To connect an account through Plaid, grant fresh consent. Teller enrollment tokens cannot authorize a Plaid Item.

For troubleshooting, check the configured environment on the source setup screen and ensure both services use it. Start a new attempt if the browser handoff expired. When a bank asks for renewed consent, reconnect from the existing stream. Never paste setup links, tokens, operator files or bank data into logs or support messages.

### Catch-up and recovery

Lucid saves each complete Transactions Sync delta locally before indexing its postings. A catch-up job yields between postings after 40 entries or about four minutes. Its next slice becomes eligible one minute later. A restart resumes from the last durable posting, including any interrupted document. The provider cursor advances only after Lucid has applied the entire delta. Back up the database normally to preserve unfinished work together with the corpus.

Temporary outages, rate limits and local processing timeouts retry after 5, 10, 20, 40, 80 and 160 minutes, then every four hours. The stream shows the next eligible time. A completed sync restores the configured polling interval. An expired bank login requires reconnecting the existing stream. Removed Items need a new connection. Invalid backend credentials or an unsupported transaction history pause polling and display the required action. Previously disabled connections retain their setting after upgrade.

### Provider transaction categories

When Plaid supplies a personal finance category or raw merchant category code, Lucid retains the supplied values. The document detail endpoint `GET /api/documents/{document_id}` exposes current values under `source_meta.plaid_transaction_categories`. Read `personal_finance_category` for Plaid's category fields and `merchant_category_code` for its original string, including leading zeroes. Missing fields remain absent.

A historical category supplement is an immutable `source_observations` row of type `transaction_categories` under the original stream and transaction external ID. It references the original transaction observation's ID and fingerprint. Lucid's `current_categories` reader fills missing fields from a matching supplement. The document must point to that exact observation and fingerprint. A newer ordinary transaction observation supersedes the earlier version and its supplement. A later sync that confirms the same supplemented facts keeps the existing analysis. An explicit category withdrawal or transaction removal clears the affected current values. The supplement leaves earlier Understanding revisions and the stored sync cursor intact.

## Recurring Sandbox sync during maintenance

With the general worker held, an optional dedicated worker can run initial, manual and scheduled Plaid Sandbox polls. It checks the configured Sandbox profile and the selected stream before each claim and again under the stream's polling lock. The general scheduler, production connections, and other providers keep their existing policy. A local model configuration is required for transaction processing.

For a maintenance installation with the reviewed database mapping and locally available images, place `compose.plaid-sandbox.yaml` beside the installed `compose.yaml` and `compose.maintenance.yaml`. A private `.plaid-sandbox-enabled` marker selects the extra service in the installed `./lucid` launcher. Activate with `./lucid sandbox-start`, inspect with `./lucid status`, and pause with `./lucid sandbox-stop` before a planned Sandbox wipe. The pause persists across normal launcher starts until explicitly re-enabled. Keep the maintenance overlay in place throughout. Restarting the API does not terminate the separate Sandbox worker. Stop it before disconnecting and inventorying a test stream for erasure.

Manual sync and new activations share a per-stream native queue and deduplication lock. Every 30 seconds the worker checks for streams whose configured polling interval (normally four hours) has elapsed. Explicit manual sync can run sooner. The worker records native job history and retries interrupted work after the old heartbeat expires. Existing legacy jobs are adopted in place when the opt-in `LUCID_SANDBOX_LEGACY_JOB` matches the eligible head; otherwise native cancel-and-defer preserves the old history and the new request together. Jobs for other streams or providers stay untouched.

Include all active Compose files when running the backup utility. The maintenance launcher and backup wrapper must use the same overlays and immutable backend image as the running API and workers. Backup quiesces the sidecar, resumes only services that were running, and leaves restored isolated projects stopped. Preserve the release receipt and Sandbox ID-hash inventories separately from the private backup.


The same worker also analyzes transaction documents from automatic Sandbox imports using the configured local models. The native analysis request becomes eligible only after the document and its originating transaction observation are durably linked to the same Sandbox stream and profile. A later transaction revision can produce a new analysis generation. Manual Understanding requests and documents from other sources retain their existing worker policy. Each completed request has a stored Understanding report; partial analysis reports retain the stages that succeeded and explain incomplete stages. A deployment can adopt a reviewed set of pending pre-upgrade native IDs with `LUCID_SANDBOX_ANALYSIS_LEGACY_IDS`; leave it empty for new installations.

## Switching the held installation to Production

Complete the Sandbox analysis and take the maintenance-aware backup before switching. Use
`./lucid sandbox-stop` to quiesce the Sandbox worker. Install the reviewed backend, launcher,
`compose.maintenance.yaml`, and `compose.plaid-production.yaml`. Set the private operator
configuration to `LUCID_PLAID_ENVIRONMENT=production` with the Production secret and client ID.
Run `./lucid production-start`. Its local configuration check requires the matching environment
and local model endpoints. It starts the API and Production sidecar. The ordinary worker retains
the maintenance hold. The marker survives normal restarts. Use `./lucid production-stop` to
quiesce Production, including before changing the operator credentials again.

Starting the service does not link an institution. The operator grants consent in Plaid Link and
selects accounts in Lucid. The initial sync, manual sync, scheduled polls, and automatic local
Understanding then use queues scoped to the Production stream and analysis run. Each new
transaction evidence snapshot records its originating environment and a fingerprint of its client
profile. Historical Sandbox jobs and tokens retain their original environment. Production does
not adopt pending jobs from a shared queue. Include the active provider overlay when taking the
maintenance backup so its writer is stopped and resumed only if it was running.
