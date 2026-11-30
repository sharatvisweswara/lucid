# Privacy read-only source

Privacy is a source adapter on the ordinary stream worker and document pipeline.
It imports payment evidence, not a bank ledger. Plaid is a separate bank source;
transaction ↔ email matching, transfers, totals and automatic financial
confirmation are separate work.

## Connect

After deploying this version and applying migrations, open **New Entry → Privacy**.
Enter the API key in the masked field and choose **Import transactions since**
(initially 30 days ago). Connect validates both list endpoints, then commits the
encrypted credential, source and first native poll job together. Failed
validation or queueing leaves no half-created source. This release uses the
documented live Privacy API only; automated acceptance uses provider fixtures,
not an assumed sandbox endpoint.

An API key comes from the user's own Privacy account. Do not paste it into chat,
put it in a committed file, or copy one from Lucid Archive automatically. No live account
was connected during implementation. The source is one account connection per
environment; connecting another source over it returns an existing-source error.
Credential rotation UI and multi-account enrollment are not included in this slice.

The adapter permits only `GET /v1/cards` and `GET /v1/transactions` at
`https://api.privacy.com`. Redirects, arbitrary hosts/paths and mutation methods
are unavailable. Adapter read-only behavior does not restrict the API key's
powers outside Lucid. No individual-card lookup, PAN/CVV/expiry collection,
card creation, payment action, CLI financial action or MCP mutation is added.
The endpoint and authentication contracts are documented in Privacy's official
[cards reference](https://developers.privacy.com/reference/get_cards-1) and
[transactions reference](https://developers.privacy.com/reference/get_transactions-1).

## Credentials

New email passwords, Jira/GitHub API tokens and Privacy keys use
`encrypted_secrets` in Postgres, encrypted with Fernet. A source holds only a
`secret_id`; ordinary API responses omit the secret. Native job arguments carry
only the source ID. The worker decrypts credentials at execution time.

API and worker must share the same `LUCID_ENCRYPTION_KEY` from the private
backend environment file (selected by `LUCID_ENV_FILE`, otherwise `.env`).
Provisioning writes that file atomically with private permissions. Never replace
the key casually: a different key cannot decrypt existing credentials. Restore
requires the matching key as well as the database. Older existing connectors
also support a keychain fallback via `secret_ref`; Privacy creates encrypted DB
secrets and does not use Lucid Archive's keychain. See
[server configuration](../history/server-configuration-2026-11-14.md) and
[backup/restore](backup-restore.md).

Provider facts and documents have the same database/backups access boundary as
the rest of the private corpus; they are not individually Fernet-encrypted.
Secret encryption protects credentials, not the whole corpus.

## Sync and processing

The ordinary scheduler checks due streams every minute. New Privacy streams default
to a five-minute interval; settings, queue availability and provider backoff affect
actual timing. Each poll reads at most one
10-record card page and one 10-record transaction page. Responses are capped at
1 MiB, individual HTTP calls at 20 seconds, and the entire poll at 600 seconds.
Setup has the shared 15-second deadline. Pages and processing are sequential;
there are no hidden downloads, live model evaluations or hosted fallbacks.

The transaction scan starts at the selected date and freezes its exclusive end
date until that scan completes. Subsequent cycles revisit the entire selected
history so old pending records and later settlement/refund changes can update.
It is not a newest-ID-only cursor. Large histories take several scheduled polls;
use the normal **Sync now** control to continue sooner. Privacy's page API does
not provide a database-style snapshot: moving pages may require a subsequent
scan to pick up changes. The integration does not promise audited completeness.

A page advances after its items have been captured and indexed; required
Understanding can still be queued or running. On failure, earlier captured items
stay saved and the page retries; unchanged indexed documents are not reprocessed
merely because analysis is still pending. Check document processing and
[Understanding](document-understanding.md) separately from provider sync.
Per-source advisory locking serializes polls. Authentication refusal disables
the source with a fixed message. A rate limit preserves progress and respects a
bounded Retry-After delay. Transient failures use the normal source failure
counter; cancellation propagates instead of being reported as success.

Activity records the ordinary sync/processing stages and safe counts. Source
setup distinguishes **Sync completed** (one poll) from **Import continuing**
(more history pages). `sync_coverage` exposes the selected start, last scan's
exclusive `checked_before`, continuation state and next page, without exposing
the credential or full cursor.

## Provider facts and generic understanding

`source_observations` is a generic, append-only provider-fact journal keyed by
source, record type and external ID. Identical consecutive observations reuse
the latest version; changed values append, including a return to an older value.
Only adapter-allowlisted fields persist. Card snapshots keep masked attribution;
transaction snapshots retain exact integer amounts, status, events and funding
references. Unknown fields, full card numbers, CVV and expiry are discarded.
Observation payloads are independent of model success; an optional document
pointer identifies the derived view. Source deletion removes its observations
and encrypted secret under the existing source lifecycle, while retaining
unlinked documents. Document metadata retains the local-only restriction.

Each transaction has one stable document per source/provider transaction ID.
An update reprocesses that document in place and retains earlier observations.
Its provider observation ID and fingerprint are in source metadata. Monetary
roles remain separate; `merchant_currency` applies to merchant amounts, and is
never silently applied to authorization, settlement or funding amounts where
the response supplies no currency. Known display exponents are formatted with
Decimal; unknown exponents remain exact units. Do not compute combined spend
from these document projections.

The `decimal-money-v2` model projection supplies known monetary values as exact
decimal strings (`"22.99"`, not `2299`). Unknown currency/exponent means no
displayable model value; the exact integer remains in the provider observation.
Raw event amounts with unreported currency are excluded from model input, and
events are explicitly identified as stages of one transaction. A registered
Finance summary rule rejects currency amounts that differ from the typed source
values and supplies a deterministic source fallback. It also validates retained
typed minor-unit evidence using its explicit exponent. Source normalization
revision is checked separately from provider fingerprint, so an unchanged
provider record can refresh an outdated document projection on ordinary sync.

The adapter passes typed structured facts and the unstructured merchant
description through the existing `AcquiredContent`/evidence seam. Finance is a
declared topic; shared classification, class dispatch, multi-object extraction,
summaries and entity validation are unchanged. Topic-only Finance currently has
no model extraction fields; authoritative provider observations supply the
values. Other extractable classes can still run if the text supports them.
Opaque transaction/card/funding references stay out of model text and embeddings.
There is no shared `if is_finance` processing path.

This source declares the generic `local_only` processing policy. Ingestion and
analysis/retries refuse hosted LLM, embedding or understanding endpoints before
inference. Ask and chat corpus tools check source participants before sending
context; stored chat source citations/tool traces retain that check across
provider changes. A refusal returns a fixed local-model-required message.
Ordinary source/search/document APIs still expose the user's own records without
calling a model; external MCP clients control their own downstream use.

No association is created or confirmed by this adapter. Plaid and the
bounded cross-source pilot can consume the typed facts through registered
builders and the existing proposal/decision/review services.
