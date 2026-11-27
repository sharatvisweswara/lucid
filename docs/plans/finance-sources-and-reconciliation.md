# Finance sources, supporting documents, and money movement

Provider update, 2026-11-26: customer-posted July 2026 withdrawal notices mean
Teller cannot serve as the live account-posting provider. The isolated
[Plaid Sandbox spike](../history/plaid-sandbox-spike-2026-11-26.md) passed browser
OAuth/MFA, selected-account reads, encrypted restart and replay. The user deferred
free Trial/public-repository preparation until the project name is resolved.
Do not publish the private repository or treat Sandbox evidence as live coverage.

Queue update, 2026-11-26: the Lucid rename is the sole current implementation
focus. Immediately after it settles, the user requests removing Teller.io and
integrating the proven Plaid spike into the app, because Teller's API is shut
down (user-provided context). Reconcile this existing plan into that bounded
replacement before implementation; do not build another standalone spike or
attempt live Teller calls. License selection is deferred and the repository
stays private; the separate live Plaid credential-rotation action remains open.
See [current sequencing](../roadmap.md#current-focus).

Status: **queued next after the Lucid rename**, reprioritized by the user on 2026-11-26;
requested 2026-11-16. The user subsequently authorized implementing Privacy first.
The read-only Privacy slice is implemented, locally verified and installed after
the user-approved app/backend restart; selected live-account acceptance remains open.
Teller was subsequently authorized, implemented using Lucid Archive source and locally
verified. On 2026-11-26 the user approved Lucid Archive application/certificate reuse in
development mode for real accounts; backend installed/healthy and signed app
relaunched with native Teller setup verified. No Lucid Archive enrollment tokens
were copied or real banks called; user authorization/account selection and live
acceptance remain open. See [Privacy acceptance](../history/privacy-read-only-2026-11-25.md),
[Teller acceptance](../history/teller-read-only-2026-11-25.md) and
[Teller setup](../guides/teller-source.md).

Architecture constraint added 2026-11-16: acquisition and provider normalization
belong in stream handlers. Classification, class-based information extraction,
association proposals, provenance and review must be generic, extensible
capabilities; no `if is_finance` branches in the shared pipeline. Domain schemas,
extractors, association builders and exact-value constraints may be registered
for content classes without making the orchestrator domain-specific. The finance
model below describes required facts/invariants, not a separate specialized
pipeline. The Astra research, isolated multi-domain spikes and installed generic
foundation satisfy the earlier architecture-research prerequisite; do not
rebuild the shared framework to add these providers.

2026-11-25 reconciliation: source-role/grouping repairs, persistent corrections,
registered builders, review and confirmed-only reads are installed. The approved
24-document pilot completed and the user confirmed all ten current Amazon
exact-order pairs. The separately approved scoped Amazon exact-reference policy
is enabled; it does not authorize financial fuzzy matching. See
[the generic supervised pilot](generic-knowledge-supervised-pilot.md).
Order/reservation extraction is not a payment ledger.

The isolated D3 email-pair spike retained useful raw judgments, but hiding order
IDs does not reproduce natural bank/card evidence. The next priority is real
Privacy/Teller source coverage, followed by cross-source matching with amount,
currency, date-role and merchant/account context. No additional email-only
ablation is a prerequisite. New financial associations remain review-first.

## Outcome and scope

Lucid should explain a financial transaction with its source record, related
order/receipt/invoice emails and documents, and any corresponding movement in
another owned account. Support **Teller and Privacy.com**, reusing Lucid's
existing email and document ingestion. CSV is explicitly out of scope for now.

Example outcomes:

- Open a card charge and see its order confirmation, invoice attachment,
  shipment/delivery updates, merchant attribution, and match explanation.
- Open an order email and see its related payment(s), or an honest unmatched
  state when no payment is available.
- See a checking debit and savings credit as two account postings belonging to
  one transfer, with both dates and account balances preserved.
- Understand a credit-card payment or Privacy-funded purchase without counting
  its funding movement as another purchase.
- Ask structured questions about amounts/accounts/dates and follow citations
  to both financial facts and supporting documents.

This is financial knowledge and reconciliation inside the existing
Python/Postgres/API/Procrastinate architecture. It does not introduce a second
database, daemon, general plugin marketplace, budgeting product, payment
initiation, card creation, tax advice, trading, or a Lucid Archive data migration.
This is the next P1 source expansion. Outstanding private-release credentials
and unrelated email-only experiments do not block offline adapter development;
live provider access remains a separate enrollment and data-scope gate.

## What Lucid Archive actually provides

Historical read-only source audit (2026-11-16): `/Users/sharat/Projects/lucid`, HEAD `050e41b`.
The following conclusions come from the checked-out implementation, not just
its older architecture descriptions.

| Source/capability | Observed Lucid Archive behavior | Lucid plan |
|---|---|---|
| Teller | `plugin_teller/client.py`, `poller.py`, and `plugins.py`: certificate/key plus enrollment token; accounts, transactions, balances; per-account state and scheduled polling | Port the small provider adapter and identity/state concepts into Lucid's server conventions |
| Privacy.com | `plugin_privacy/client.py` and `poller.py`: card/transaction reads become attribution events, not an independent bank ledger | Preserve card activity and merchant/funding evidence; attach it to account postings without creating duplicate spending |
| Email | `plugin_email/poller.py`, `lucid-parsers/extractor.py`: extract orders and receipt fields from emails | Reuse Lucid's admitted emails/attachments; add structured financial evidence extraction, not another IMAP connector |
| Receipt matching | `core/services/receipt_sync.py`: amount tolerance and date window, closest candidate; unmatched events retained | Reuse the unmatched/rematch flow, but require currency, merchant/identifier evidence and ambiguity handling |
| Transfer detection | `core/services/ledger.py::_has_matching_household_transfer`: opposite amount in another account within two days informs budget-role inference | Build durable, reviewable transfer relationships; Lucid Archive's helper does not itself persist a paired money-movement graph and does not check currency |
| Dedup/lifecycle | `core/services/ledger.py` matches external IDs within account, then merchant/amount/date; Teller poller skips previously seen IDs | Preserve source observations and reconcile updates; do not copy heuristics that can merge repeated purchases or miss updates |

Lucid Archive's receipt matcher as inspected does not constrain merchant or currency,
and selects one result rather than representing ambiguity. Its extractor's
actionable path focuses on confirmations/shipments; Lucid also needs
delivery, cancellation and refund evidence, including messages with no total.
These are specific adaptation requirements, not claims about Lucid Archive's acceptance
status. No Lucid Archive database, CSV export, credentials or runtime was read.

### Ownership boundary

Recommended: independent, read-only Teller/Privacy adapters in Lucid, reusing
reviewed code and fixtures where suitable. No runtime dependency on Lucid Archive and no
direct reading of its SQLite database, Keychain entries, or internal event tables.
If both applications later run, each owns its connections and derived opinions;
there is no implicit bidirectional sync. Confirm whether the existing Teller app
configuration/enrollments may be reused before enrollment work; never silently
copy a token or certificate out of Lucid Archive.

An alternative Lucid Archive read API could avoid duplicate provider polling, but makes
Lucid depend on Lucid Archive availability, API coverage and lifecycle. Defer it unless
the user chooses Lucid Archive as the sole finance source of truth.

## Data model: separate facts from associations

Keep structured amounts and relationships in Postgres. Generic document text,
LLM entities and vector similarity are not authoritative financial records.
Proposed names are design targets, not migrations created by this plan.

| Record | Responsibility and key constraints |
|---|---|
| Finance connection | Existing `Stream` with new explicit Teller/Privacy kinds; selected scope, environment, encrypted secret reference and lifecycle. One Teller enrollment may expose many accounts. Preserve sandbox/production separation. |
| Financial account + provider identity | Canonical owned account, institution, type, currency and masked display identifier. Provider identities scoped to connection/environment. Reconnecting or importing an overlapping account needs explicit identity mapping; matching institution/last-four is insufficient. |
| Payment instrument | Privacy card/funding-source references and masked display facts. A virtual card is not automatically another cash account or another purchase. No PAN/CVV collection. |
| Source observation | Append-only versioned provider payload/fingerprint, provider object/account identity, fetched time and source status. Repeated identical payloads are idempotent; changed payloads append a version. Protect raw payload access; exclude it from prompts and routine logs. |
| Account posting | Stable canonical posting referencing supporting observations; exact signed amount, ISO currency, authorization/posting dates, status, raw descriptor and optional resolved merchant. Multiple observations may describe the same posting. Opposite sides of a transfer remain separate postings. |
| Balance snapshot | Account, provider as-of/fetched times, currency, balance kind and value. Never mix available and ledger balances or pretend incomplete transaction history reconstructs an opening balance. |
| Purchase/order + document evidence | Merchant-scoped order identifier where present, event type, observed amounts/currency, references to existing document IDs and exact source spans/page/attachment. Multiple orders per document; multiple documents per order; unknown fields stay null. |
| Evidence association / allocation | Typed posting↔order, posting↔document, order↔document and Privacy↔posting links, with evidence, proposal/confirmed/rejected state, rule version and review history. Explicit join tables/FKs rather than unchecked polymorphic IDs. Monetary allocations carry exact amount/currency. |
| Money movement + legs | Transfer/card-payment/funding relationship with posting legs, source/destination accounts, status and evidence. A posting cannot be consumed by two accepted movements. Partial/unmatched legs remain visible. |
| Match decision | Candidate set, finite reason codes, input versions, score semantics, manual accept/reject/unlink and supersession. Rejected pair constraints and user-confirmed choices survive recomputation. |

Use integer minor units with currency exponent metadata, or a single explicitly
specified exact Decimal convention; never binary floats. Proposed default is
minor units plus currency/exponent. Preserve provider amount/sign in observations
and normalize account-holder cash-flow direction through tested account-type
mappings. Do not assume all currencies have two decimals or all account types
use the same provider sign convention. Unknown sign/currency stays unresolved.

Finance tables are authoritative. Optional deterministic document projections
can make a posting discoverable in the corpus, with a stable mapping back to its
financial ID; they must not become another ledger or be counted separately.
Current `links` has document-only FKs, so expose typed financial associations
through the shared service/API rather than overloading document IDs or storing
account numbers as generic graph entities. Reuse document links for email↔invoice
attachments and any derived document views.

## Provider lifecycle and operations

### Teller

Connect flow: configured server credentials → bounded read-only validation →
Teller Connect in a browser → selected accounts → persist connection/secret and
queue first sync atomically → visible progress and results. A successful browser
enrollment is not proof that the API and worker can use the certificate and token.
Use a one-use server-bound handoff/nonce; Tauri and a remote server need a
reviewed browser-return path, not a certificate embedded in the app.

The official [authentication contract](https://teller.io/docs/api/authentication/)
requires mTLS for real account data. Mount certificate/private-key material
read-only into API/worker as needed, outside images and frontend bundles, with
rotation/expiry diagnostics. Store enrollment tokens through Lucid's existing
encrypted-secret service, not Lucid Archive's desktop Keychain convention.

Discover capabilities and accounts, then track checkpoints independently per
account. Commit observations, normalized changes and checkpoint in short local
transactions; no transaction spans provider HTTP. Pagination/failure/cancellation
must not advance past unpersisted work. Bound pages, bytes, time and backfill;
expose continuation state and retry/backoff for rate limits.

Revisit a rolling interval and unresolved pending objects instead of stopping at
the newest previously seen ID. Teller's current [transaction documentation](https://teller.io/docs/api/account/transactions/)
describes changing pending/posting dates and occasional replacement IDs. Treat
replacement matching as a separate evidence-based operation; retain ambiguity
and history. Disappeared pending activity is not a posted debit, refund or proof
of cancellation. Do not erase a posted record just because a later page omits it.

### Privacy.com

Validate API access, then read paginated cards/transactions. Persist repeated
status/amount changes, not only unseen transaction tokens. Preserve authorization,
settlement, return/void and funding observations; distinguish declines and voids
from completed spending. The current [transaction schema](https://developers.privacy.com/docs/transactions)
contains distinct authorization/settlement amounts, card and funding references.

The first release treats Privacy as payment/merchant evidence. A matching Teller
bank debit plus Privacy charge is one purchase/funding chain, not two expenses.
If no account posting matches, show unmatched Privacy activity with its own
coverage label; do not silently add it to a combined account-spend total.
Funding can be batched or delayed, so amount/date similarity alone cannot prove
a one-to-one relationship. Opaque funding tokens are not bank account identity.

Use a GET-only adapter allowlist. Provider credentials may have broader powers;
read-only behavior here does not imply provider-enforced read-only permissions.
No payment/card-control endpoints or MCP actions are introduced.

### Shared operational expectations

Reuse source setup/queueing locks, worker scheduling, encrypted secrets and
Activity. Activity should show discovery, pages/accounts processed, inserted,
updated, unchanged, pending, unmatched and failed counts plus safe error codes.
Per-account failure must not masquerade as a fully fresh enrollment. Distinguish
zero changes from incomplete history, disconnected credentials, stale balances
and partially completed backfill. Best-effort Activity recording must never be
used as the transaction commit/checkpoint correctness mechanism.

Disable pauses future polls without deleting history. Disconnect/revoke and
delete-with-data are separate explicit actions. Backup/restore must cover the new
tables, encrypted tokens and separately mounted certificate/key recovery policy.

## Associating transactions with emails and other documents

1. Extract typed evidence from the admitted source body and attachments, not the
   generated summary: merchant, merchant-scoped order/invoice IDs, event type,
   exact reported totals/currency, dates, items, payment method hints, and source
   spans. Validate model output against source text. Missing/truncated/failed OCR
   evidence remains unknown. A delivery message with no amount can still join an
   existing order by a sufficiently scoped identifier.
2. Generate bounded candidates with structured currency/amount/date predicates,
   merchant aliases, order/reference IDs and account/payment-instrument hints.
   Merchant normalization keeps the raw name; generic entity extraction and
   URL/tracking tokens must not invent a merchant/order identity.
3. Apply hard contradictions before ranking. Different currencies, incompatible
   accounts and already allocated amounts constrain the proposed relation.
   Identifier contradictions are namespace- and relation-specific: different
   Privacy/Teller IDs are normal, not evidence of different purchases; conflicting
   complete merchant-scoped order IDs matter for a same-order proposal. Time
   windows vary by authorization, shipment, posting and refund;
   do not use one arbitrary universal window or same-day equality.
4. Rank with explicit reasons. Validated transaction references and multi-field
   evidence support suggestions, not automatic attachment. Amount/date alone
   cannot establish a match. Multiple close candidates stay ambiguous; never
   pick the first/earliest tie silently.
5. Store suggestions separately from confirmed relationships. Require explicit
   confirmation for new financial pilot relations. The existing Amazon policy
   remains narrowly scoped; cross-source fuzzy or amount/date-based automatic
   confirmation needs a separate user decision and representative evidence.
6. Re-run when either side arrives/changes: email before charge, charge before
   invoice, later Privacy details, pending→posted transition, attachment ready,
   or corrected extraction. Version jobs and reject stale results. Reviewed
   decisions and rejected pairs survive replay; changed underlying facts surface
   a conflict for review instead of silently retaining a now-invalid allocation.

Model many-to-many from the start: one order charged in two shipments, a payment
covering two invoices, an email containing several orders, partial refunds, tips,
taxes, discounts and subscription renewals. Distinguish an order total from an
actual charge. An allocation cannot exceed available posting/order amounts;
unknown totals are not forced to balance with invented adjustments. Repeated
same-price purchases remain separate. Refunds link to an original purchase with
their own posting; cancellation/delivery emails alone create no money movement.

Email scope remains exactly the user's existing capture selection. Finance
matching does not fetch skipped bodies, switch Starred/Flagged to all-mail or
search arbitrary archived mail automatically. Show a coverage warning and an
explicit capture/import action when evidence is missing. Use existing admitted
emails/PDFs/receipts/invoices/statements before considering any separate source.

## Tracking money across accounts

Distinguish three concepts: duplicate observations of one posting, supporting
Privacy/receipt evidence for a purchase, and two distinct postings representing
a movement. The last case must never be deduplicated into one account posting.

First reviewable transfer-candidate scope: same currency, opposite equal amounts,
distinct confirmed-owned accounts, plausible dates, and a reliable shared
reference or strong account/counterparty evidence. Build a candidate graph and
enforce one accepted use per leg atomically; repeated $500 movements must not
be paired greedily. A provider label `transfer` is evidence, not proof that both
accounts are owned. Do not infer ownership from names or last-four alone.

| Case | Required handling |
|---|---|
| Checking −$500, savings +$500 | Preserve both postings; one confirmed internal transfer; exclude from consolidated income/spending, retain in each account cash flow |
| Checking −$300, credit account payment credit | Card-payment movement; original card purchases remain expenses; payment does not become another expense |
| Privacy purchase + bank funding debit | Preserve attribution and funding relationship; one chosen ledger representation, no duplicate purchase |
| One side delayed or account not connected | `Awaiting counterpart`/`External or unresolved`; never manufacture the missing leg or claim complete reconciliation |
| Same amount/date but two plausible counterparts | Ambiguous proposal; user chooses; no silent tie-break |
| Transfer fee, batched funding, split movement | Explicit multi-leg allocation/fee where evidence permits; otherwise review; no unexplained amount tolerance |
| Cross-currency transfer | Preserve both native amounts/currencies and observed fee/rate evidence; manual association initially, excluded from same-currency auto-pairing |
| Loan/investment/payment-service transfer | Do not classify all of the debit as internal transfer: interest, fees, assets and outside recipients need distinct evidence; suggest/review initially |

A match group is an observation of money movement, not permission to initiate
one. Relationship state can be proposed, awaiting counterpart, confirmed,
rejected or invalidated. Detected anomalies mean unresolved evidence, not a fraud
finding. Unknown/one-sided transfers remain a separate reporting bucket.

## Product and query surfaces

- **Sources:** add Teller/Privacy, select accounts, validate, sync immediately,
  repair credentials, inspect per-account freshness and backfill coverage.
- **Finance view:** filter account/date/currency/status; inspect exact postings,
  Privacy attribution, orders, document evidence, transfer legs and match reasons.
  Show data coverage before totals. Reuse existing document detail rather than
  inventing another email reader.
- **Document detail:** related transaction/order/movement cards, proposed versus
  confirmed labels, bidirectional navigation and confirm/reject/unlink actions.
- **Review queue:** ambiguous/unmatched/conflicting cases, not every imported
  posting in the ordinary document inbox. Manual correction is reversible.
- **Activity:** sync and reconciliation progress, no raw financial payloads.
- **API/CLI/MCP:** thin adapters over a shared finance query/reconciliation service.
  Numeric questions use bounded typed SQL filters/aggregations; LLMs explain
  retrieved facts rather than calculate totals from chunks or issue arbitrary SQL.

Totals must state coverage, account set, currency, date basis, posted/pending
status, internal-transfer treatment and unresolved movement counts. Never add
currencies without an explicitly sourced FX policy. A receipt/order projection
is evidence, not additional spend. Define a finance citation target for posting
ID + observation version, alongside document/page/span citations; current
document/chunk citation contracts alone cannot cite a precise bank fact.

Financial extraction/matching uses local inference by default. Lucid's
existing optional cloud model configuration must not silently send account
payloads, receipts or transaction histories externally. Any future cloud use
needs an explicit finance-specific opt-in and bounded disclosure. Account IDs,
tokens and tracking links do not belong in embeddings or routine logs.

## Next cross-source assessment

Use real, authorized records whose identifiers naturally differ or are absent,
rather than treating hidden-ID email interventions as financial accuracy evidence.
Preserve provider amounts and dates with their roles: authorization versus settled
charge, purchase versus funding, and occurrence versus posting date. Keep exact
currency and amount comparisons deterministic. Models assess ambiguous evidence;
they do not calculate ledger totals or replace structured provider facts.

After candidate narrowing, use a bounded local D3 assessment through the shared
association seam. Retain independent same/different/sufficient-evidence judgments,
both input orders and raw outputs for analysis; do not collapse them into an
unvalidated automatic-confirmation threshold. Strong disagreement, missing
evidence or several plausible candidates stays unresolved for review.

Evaluate ordinary purchases and nonmatches as well as repeated same-price
purchases, merchant descriptor differences, authorization/settlement delays,
split charges, refunds, batched funding and paired transfer legs. Report candidate
coverage, ranking quality and review load separately. Amount/date equality alone
is insufficient; no further hidden-ID run is needed before this pilot.

## Build order and acceptance gates

| Slice | Deliverable | Acceptance before the next slice |
|---|---|---|
| F0 — Provider contracts and fixtures | Map provider/account identities, amount/date roles, observations and citations onto the installed shared lifecycle; sanitized fixtures for both providers | Deterministic mappings distinguish purchases, funding, duplicates and transfers; typed provider fields retained without LLM re-extraction; no domain branches in shared orchestration |
| F1 — Privacy read-only source | Implemented, locally verified and installed: GET-only card/activity sync, validated encrypted setup plus atomic native first poll, versioned observations, generic transaction documents, Activity/history coverage and local-only processing | Fixture lifecycle, replay/crash boundaries, native worker and generic policy checks passed. Installed backend ready and native setup visible; authorized selected-history live acceptance remains open. No real-provider/inference throughput claim. |
| F2 — Teller read-only source | Implemented and locally verified: Lucid Archive-adapted enrollment and mTLS, encrypted selected-account setup, observations/postings/balances, immediate bounded sync and account inspection; installed in development mode with approved certificate reuse | Fixture queue/worker, real loopback mTLS, replay/update/partial-failure and desktop/narrow browser checks passed. Backend healthy; native Teller setup verified after relaunch. Bank enrollment and selected-account live acceptance remain open. |
| F3 — Cross-source association pilot | Registered builders reuse existing extraction/review services for email ↔ Privacy and Privacy ↔ Teller; bounded D3 assessment of ambiguous pairs | Naturally differing IDs supported; ordinary matches/nonmatches reviewed; amount/currency/date roles and merchant evidence explicit; splits/refunds/ambiguity handled; veto/undo survives reruns; suggestions stay separate from facts |
| F4 — Money movement | Persistent paired/multi-leg movement records, review and reporting treatment | Savings transfer and card payment traced end to end; ambiguity/one-sided/FX/fees/batches stay explicit; no leg double-used under concurrency; account cash flow preserved and consolidated totals not doubled |
| F5 — Retrieval and operational release | Finance view/review, typed API/MCP queries and citations, backups, diagnostics and documentation | Exact totals with coverage semantics; citations resolve to source versions/documents; disconnect/reconnect/delete/restore checks; M4 workload and real-provider end-to-end walkthrough |

Privacy is sequenced first as a small route to purchase/merchant evidence;
Teller adds account postings and transfer counterparts next. This ordering is an
implementation judgment, not a claim that either provider's live setup is ready.
F0 fixture/contract work can cover both without credentials. F3/F4 reuse the
installed matching/decision infrastructure; they do not require another generic
framework. Do not wait for a full finance dashboard before the cross-source pilot.
Privacy was implemented directly under the user's subsequent instruction; no
new implementation workers were dispatched. Its F0 provider mappings and generic
observation journal are in place; F2 Teller mappings and setup are also implemented
and locally verified. The full ledger,
allocations and finance query surfaces are not prerequisites to the installed
generic pipeline and have not been implemented by F1.

Validation must cover out-of-order pages and arrivals, duplicate enrollments,
same account in two feeds, stale async decisions, lost responses, restarts,
currency/sign/account-type cases, pagination limits, clock/date boundaries,
incomplete capture, cancellation, and sensitive-data redaction. Provider sandbox
and deterministic fixtures support development; release acceptance requires a
user-authorized selected-account check against real provider data. No personal
financial data enters committed fixtures or CI artifacts.

Use a reviewed, representative held-out match set. Report false confirmed links,
candidate recall, ambiguity/unmatched rates and manual review load separately.
Do not pick numeric confidence thresholds from synthetic data or reuse the
email-decider shadow vote as financial authority. Freeze rules and thresholds
before held-out evaluation; deployment starts review-first.

## Risks and decisions before implementation

| Risk | Planned control |
|---|---|
| Wrong associations look more certain than missing ones | Evidence-first ranking, hard contradictions, ambiguity states, review-first rollout and persistent correction history |
| Duplicate financial representations or missing lifecycle updates | Provider observations separated from postings/evidence, versioned replay, pending reconciliation and explicit source accounting roles |
| Transfers distort totals | Separate posting legs, confirmed ownership, exact currency, no greedy pair consumption, explicit unresolved bucket |
| Lost evidence from selective capture/OCR/long emails | Preserve capture policy; show scope/truncation limitations and let the user add missing documents |
| Provider gaps, stale balances or disconnected certificates | Capability discovery, bounded polling/backfill, per-account freshness, visible repair/expiry diagnostics and live acceptance |
| Sensitive data crosses model/log/backup boundaries | Local finance inference, encrypted tokens, private mounted key material, minimal embeddings/logs, tested recovery and explicit deletion semantics |
| A second full finance app takes over Lucid | Limit scope to source facts, evidence, reconciliation and retrieval; no budget engine, payment controls, CSV or multi-aggregator platform |

Settled planning defaults: Lucid owns independent read-only connections;
Teller is the account-posting source; Privacy is attribution/funding evidence;
same-currency owned-account transfers first; broader matches review-first;
existing email capture remains unchanged. Offline contracts/fixtures do not need
provider secrets. Before live enrollment/import, establish the selected accounts,
history window and connection material; ask explicitly before reusing Lucid Archive's
Teller app/enrollment. Enter secrets through the secure setup flow, never chat.

## Source notes

Local source anchors (relative to `/Users/sharat/Projects/lucid`):

- `README.md`, `docs/architecture.md`, `docs/todo.md` — scope and deferrals.
- `packages/lucid-plugin-teller/src/lucid/plugin_teller/{client,poller,plugins}.py`.
- `packages/lucid-plugin-privacy/src/lucid/plugin_privacy/{client,poller,plugins}.py`.
- `packages/lucid-plugin-email/src/lucid/plugin_email/{poller,plugins}.py`.
- `packages/lucid-parsers/src/lucid/parsers/extractor.py`.
- `packages/lucid-core/src/lucid/core/services/{ledger,receipt_sync,attribution_sync}.py`.

Lucid anchors: `src/lucid/models/knowledge.py`, `streams/{setup,queue}.py`,
`workers/streams.py`, `secrets.py`, `activity/`, document/query/graph services,
and `docs/history/selective-email-capture.md`. Older stream architecture prose
mentions Keychain; current server code uses shared encrypted secrets.

Official provider contracts checked 2026-11-16: the linked Teller authentication,
transaction and [Connect](https://teller.io/docs/guides/connect/) documentation,
and Privacy transaction documentation. Provider eligibility, account capabilities
and credential permissions still require setup-time verification; no access or
feature entitlement is inferred from the documentation.
