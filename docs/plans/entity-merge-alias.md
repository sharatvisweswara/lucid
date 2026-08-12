# SHA-28: Entity merge and alias management

## Outcome

Give the single local Hermione user a safe way to repair duplicate extracted
entities such as `OpenAI` and `Open AI`, without turning graph curation into a
second graph platform. A user can:

- merge an existing duplicate entity into the entity whose displayed name they
  want to keep; and
- register an alternate spelling for a canonical entity so future extraction
  and name search resolve it correctly without changing existing mentions.

The implementation remains Postgres-backed, transactionally local, and shared
by the HTTP API, web UI, CLI, and MCP. It does not add a graph database or an
automatic entity-resolution model.

## Current state and constraints

- `Entity` in `src/hermione/models/knowledge.py` has only `name`,
  `entity_type`, and `description`. The database currently has raw
  `uq_entities_name_type`; `graph.service.upsert_entities()` *looks up*
  `(lower(name), entity_type)`, but the database constraint does not enforce
  that case-insensitive contract.
- `DocumentEntity` is the only stored entity edge. Its unique
  `(document_id, entity_id)` pair and `mention_count` represent document
  evidence. “Connected entities” in `get_entity_detail()` are a derived
  co-occurrence query, not rows in an entity-to-entity relationship table.
- `compute_document_links()` derives directional `same-topic`
  `from_document_id → to_document_id` rows from shared entity IDs, while
  `get_document_links()` presents both outgoing and incoming rows. It only adds
  links today; a merge changes the distinct shared-entity set, so a correct
  merge must reconcile every directional generated row whose validity or score
  can change, not merely re-point mentions. Explicit `references` links are
  independent evidence and must not be changed.
- Entity extraction is non-fatal in `_run_pipeline()` in
  `src/hermione/ingest/service.py`. Reprocessing first deletes a document’s
  `DocumentEntity` rows and calls `delete_orphan_entities()`. The latter must
  retain merged redirect rows so an old entity ID remains auditable and
  resolvable.
- Entity filters are ID-based in `docs.service.query_library()` and
  `query.service._apply_scope()`. The Entity page’s Library and Ask actions use
  those same IDs. All ID consumers must resolve a retired ID to its canonical
  entity before filtering.
- The backend’s existing entity surfaces are `GET /api/entities`,
  `GET /api/entities/{id}`, document entity endpoints, `hermione graph`, and
  MCP’s `search_entities`, `entity_documents`, and `document_entities`.
  `web/src/data/client.ts` is the required web-client seam; components must
  not call new endpoints directly.

## Product semantics (decided)

### Canonical entity

An active `Entity` is a canonical graph node: its ID, display name, type,
description, mentions, and Entity page are the durable identity shown to the
user. A merge always preserves the destination entity’s ID, name, type, and
description. The user explicitly selects the destination, so canonical-name
selection is never a heuristic such as “longest name” or “most documents.”

An entity may only merge into an active canonical entity of the same
`entity_type`. The currently accepted extractor types remain the six values in
`hermione.llm._VALID_ENTITY_TYPES`: `person`, `organization`, `project`,
`product`, `location`, and `event`.

### Merge: destructive to evidence placement, recoverable in provenance

A merge is the manual statement “these two existing graph nodes are the same.”
Within one transaction it moves every source `DocumentEntity` association to
the destination, sums `mention_count` where both entities occur in a document,
marks the source entity as retired and resolving to the destination, and
records the operation. The source entity is not deleted: its original name and
ID remain as a redirect/audit record, but it is omitted from normal lists and
cannot be selected as a merge destination.

The merged source name automatically resolves to the destination for future
extraction and searches. A source merge is idempotent only when replayed with
the same destination: it returns the existing canonical result without moving
counts again. A request to merge that source into another target returns a
stable conflict. Merging an entity into itself, an unknown entity, a retired
entity with a different destination, or an entity of another type is rejected.

There is deliberately no bulk merge and no automatic semantic merge in SHA-28.
A destructive operation requires an explicit UI confirmation, CLI `--yes`, or
MCP `confirm=true` with the two exact IDs.

### Alias: non-destructive resolution rule

An alias is a user-curated alternate name for an active canonical entity, for
example `Open AI` as an alias of `OpenAI`. Adding or removing an alias does
not move `DocumentEntity` rows, mutate historic extraction output, change the
canonical display name, or create a new entity. It changes only exact-name
resolution for later extraction and entity-name discovery.

Aliases are type-specific. Their normalized key must not collide with another
active canonical name, a retired source name, or an alias of a different
canonical entity of the same type. The canonical entity’s own normalized name
is implicit and cannot be added as an alias. If an existing separate entity
already owns the spelling, the user must merge it rather than silently
shadowing its evidence.

Use one shared `entity_name_key(name)` helper: Unicode-normalize to NFKC,
trim, collapse internal whitespace, and `casefold()`. It is intentionally a
spelling key, not transliteration, punctuation stripping, or fuzzy matching.
Thus `OpenAI` and `Open AI` remain separate until the user aliases or merges
them; case and harmless whitespace variants resolve consistently.

## Data model and migration

Create one Alembic revision after current head `7b8c9d0e1f2a` and update the
SQLAlchemy models in `src/hermione/models/knowledge.py`.

1. Extend `entities` with a non-null `name_key`, nullable self-FK
   `canonical_entity_id` (`ON DELETE RESTRICT`), and `retired_at`. A null
   `canonical_entity_id` means active canonical; a non-null value means a
   retired source redirect. Add indexes for canonical resolution and active
   name lookup. Replace raw `uq_entities_name_type` with a partial unique index
   on `(name_key, entity_type) WHERE canonical_entity_id IS NULL`.
2. Add `entity_aliases`: integer ID, `canonical_entity_id` FK to `entities`
   (`ON DELETE RESTRICT`), `name`, `name_key`, `entity_type`, `created_at`,
   and a uniqueness constraint on `(name_key, entity_type)`. Index the
   canonical FK. The duplicated type makes a lookup and uniqueness check
   direct; service validation guarantees it equals the canonical entity type.
3. Add append-only `entity_curation_events`: UUID ID, operation kind
   (`merge`, `alias_added`, `alias_removed`, and `migration_normalization`),
   canonical/source entity IDs when applicable, JSONB payload, optional
   idempotency key, and timestamp. For a merge payload, persist source and
   target names/types, source document mention counts, destination pre-merge
   counts for colliding documents, and the number of affected documents. This
   preserves sufficient local provenance for diagnosis and a future bounded
   undo feature without adding one now.
4. Backfill `name_key` with the same Python helper, before adding the partial
   unique index. Mechanically equivalent legacy rows (same key and type) are
   reconciled in the migration, not left to make the constraint fail: select
   the most-connected row as canonical (highest document count, then lowest
   ID), reparent and sum its document associations with `INSERT … ON CONFLICT
   (document_id, entity_id) DO UPDATE`, retire the losers to that canonical,
   and write `migration_normalization` events. Preserve the selected existing
   display name. This is limited to NFKC/case/whitespace equivalence; it must
   never infer that distinct keys such as `OpenAI` and `Open AI` are equal.
5. Generate the complete directional `same-topic` reconciliation after the
   migration’s entity transfer (or run the same graph service routine as a
   post-migration backfill), then assert no active-name or alias-key collisions
   remain. The migration must be one transaction and be safe to rerun only
   through Alembic’s normal single-application guarantee.

For deployment rollback, take the normal local Postgres backup first. A schema
downgrade is supported only before curation data is relied upon; it drops
alias/audit state and cannot reconstruct user intent from flattened mentions.
The operational rollback after real merges is restore from that backup, not a
blind Alembic downgrade. A user-facing merge undo is explicitly deferred.

## Service-layer design

Keep all policy and writes in `src/hermione/graph/service.py`; FastAPI, MCP,
CLI, and React remain adapters.

1. Introduce result dataclasses for an alias, resolved entity, and curation
   result. Add private resolution helpers that accept either an entity ID or a
   `(name_key, entity_type)`, follow one retired-source redirect to the active
   canonical entity, and return the resolution metadata needed by callers.
   Redirect chains are invalid state: merge writes always resolve a requested
   destination first, and the migration flattens any encountered chain.
2. Make `upsert_entities()` resolve each extracted `(name, type)` through the
   active canonical name, aliases, and retired-source names before it creates
   a new entity. Aggregate entries resolving to the same canonical ID within
   one extraction result, then upsert one `DocumentEntity` row per canonical
   entity and add their counts. Keep the existing rule that a non-empty
   extracted description fills a blank canonical description but never
   overwrites a curated description. New aliases therefore affect future
   extraction; they do not require reprocessing every historical document.
3. Implement `add_entity_alias()`, `remove_entity_alias()`,
   `list_entity_aliases()`, and `merge_entities(source_id, target_id,
   idempotency_key=None)`. Every mutation opens one async session transaction
   and acquires a transaction-scoped Postgres advisory lock for each involved
   `(entity_type, name_key)` before checking missing-row conflicts. This closes
   the create/alias race that row locks cannot protect. Use explicit
   `SELECT … FOR UPDATE` for source, target, aliases, and source associations.
   Repeated alias creation returns the existing matching alias; a conflicting
   owner returns `alias_conflict` (409).
4. For a merge, gather the source and target document associations under lock,
   record the audit payload, transfer associations with an upsert that sums
   `mention_count`, delete the source associations, set its canonical redirect
   and retirement timestamp, then reconcile generated links before commit.
   Do not delete the source row and do not call orphan cleanup on it.
5. Replace the add-only behavior behind `compute_document_links()` with a
   deterministic directional reconciler. Its complete impact set is
   `P = P_pre ∪ P_post`, where `P_pre` is every document mentioning either the
   source or destination before the transfer and `P_post` is every document
   mentioning the destination after it. Capture `P_pre` under the same locks as
   the transfer, calculate `P_post` after the upsert, and preserve both sets in
   the merge audit payload.

   For every document in `P`, delete all of its outgoing `same-topic` rows and
   recompute its outgoing rows against the full current document set, including
   every other member of `P`; update an existing row’s score/evidence when it
   remains eligible and insert newly eligible rows. This covers both visible
   directions: a stale or newly eligible *incoming* row on document A is the
   outgoing row of its source B, and is reconciled whenever B is in `P`.
   Conversely, an existing row `B → A` with `B` outside `P` is left untouched:
   B mentions neither source nor destination before or after the transaction,
   so B’s denominator and its intersection with A’s changed entity IDs cannot
   change. This proof keeps the operation bounded without an unnecessary
   corpus-wide delete, while still reconciling every directional row whose
   existence, score, or evidence can change. Delete/filter only `link_type =
   "same-topic"`; preserve `references` and every other link type exactly.

   Call the same reconciler after merge and from ordinary ingest/reprocess for
   the processed document. No stored entity-to-entity relationship needs
   rewriting: the existing co-occurrence query recalculates from the moved
   rows.
6. Change `delete_orphan_entities()` so it deletes only active canonical
   entities with neither document associations nor aliases; retired merge
   sources and audit-referenced rows stay resolvable. Make `get_entities()`,
   `get_document_entities()`, and all detail/co-occurrence queries expose only
   canonical entity IDs. Name search includes aliases and retired source names
   but returns each canonical entity once. Entity-detail reads by an old ID
   return the canonical detail plus resolution metadata and aliases.
7. Add a common `resolve_entity_scope_id()` and call it in
   `docs.service.query_library()` and `query.service._apply_scope()` before
   each `DocumentEntity.entity_id` predicate. This preserves saved Library and
   Intelligence session behavior for a bookmarked pre-merge entity ID. The
   caller gets the canonical document set; no query expansion to merely
   co-occurring entities is introduced.

## HTTP API and contracts

Extend `src/hermione/api/schemas.py` and `src/hermione/api/routers/entities.py`
without changing the current list/detail fields that existing clients read.

- `GET /entities` searches canonical names, aliases, and retired source names,
  but returns canonical `EntityModel` rows only.
- `GET /entities/{id}` resolves a retired ID and returns canonical entity
  details plus `resolved_from_entity_id: int | null`, `aliases`, and a compact
  merge/audit summary. A canonical request has null resolution metadata. This
  is a 200 response rather than a transport redirect so MCP, CLI, and the web
  client can explain the resolution consistently.
- Add `POST /entities/{entity_id}/aliases` with `{name}`; `DELETE
  /entities/{entity_id}/aliases/{alias_id}`; and `POST
  /entities/{source_id}/merge` with `{target_entity_id}` and optional
  `Idempotency-Key`. They return the resolved canonical entity and action
  summary. Use existing `APIError` JSON envelopes: 404 for missing entity or
  alias, 400 for invalid input/self/type mismatch, and 409 for an ownership or
  incompatible replay conflict.
- Add matching methods and types to `web/src/data/client.ts`,
  `web/src/data/http/client.ts`, `web/src/data/mock/client.ts`, and fixtures.
  The mock must perform the same visible canonicalization and conflict behavior
  in memory so the UI remains usable without a backend.

The existing document entity endpoints return canonical names automatically.
Add narrow API tests in `tests/test_api.py` for successful response shapes,
redirect metadata, conflicts, aliases in search, and entity-filtered Library
and Intelligence calls using an old source ID.

While wiring the contracts, correct the current MCP/service parameter mismatch:
`search_entities()` passes `limit=` to `get_entities()`, whose actual public
parameter is `per_type_limit`. Keep a single explicit limit meaning across the
HTTP route, CLI, and MCP rather than allowing this curation work to preserve a
runtime `TypeError` or three subtly different per-type limits.

## CLI and MCP

Preserve existing read commands and make old IDs visibly resolve to their
canonical entity. Add API-client methods first, then:

- `hermione graph entity merge <source-id> <target-id> --yes`;
- `hermione graph entity alias add <entity-id> <name>`;
- `hermione graph entity alias list <entity-id>`; and
- `hermione graph entity alias remove <entity-id> <alias-id> --yes`.

Without `--yes`, destructive merge/removal must refuse with an actionable
message; normal CLI error handling continues to render API error envelopes.
Update `docs/guides/cli.md` as part of implementation.

Expose matching MCP tools in `src/hermione/mcp/server.py`: exact-ID
`merge_entities`, `add_entity_alias`, `remove_entity_alias`, and
`entity_aliases`. The three mutation tools require `confirm: bool = false` and
must return a refusal unless it is true, the specified type/IDs are valid, and
the service accepts the operation. Existing `search_entities` and
`entity_documents` show the canonical identity and note a resolved old ID.
Update `docs/guides/mcp.md`. This gives MCP clients the same controlled
local-user curation capability without an AI client being allowed to fuzzy
match or auto-merge names.

## Web flow and accessibility

Build on `web/src/pages/EntityDetailPage.tsx`; do not add a graph canvas.

1. When detail response says the URL requested a retired source, replace the
   route with `/entities/{canonical_id}` after loading and show a brief status
   message that the old name was merged. This keeps shareable URLs canonical
   while old bookmarked IDs still work.
2. Add a “Manage entity” section for an active canonical entity. It lists
   aliases, adds an alias through a labelled text field, and lets the user
   remove a manual alias with a confirmation dialog. The canonical name and
   type are displayed as fixed context; aliases cannot change type.
3. Add “Merge into…” on an active entity. The dialog searches only active
   entities of the same type via the typed data client, requires one explicit
   target selection, and describes the exact source → destination choice,
   resulting display name, moved document count, and that the source URL will
   redirect. The final destructive action is disabled until a target exists;
   it then calls the merge endpoint once and shows server conflict errors
   without losing form state.
4. On success invalidate `entities`, both entity-detail keys, affected document
   entity keys, Library queries, and scoped Intelligence queries, then navigate
   to the canonical route. Keep the existing “Ask about this entity” and
   mention list on the canonical ID.
5. Use the established shadcn/Radix dialog primitives and semantic controls:
   visible labels and descriptions, focus trapped in dialogs, Escape cancel,
   Enter only for non-destructive alias submission, initial focus on the
   target search/action, focus restored to the invoking button, and an
   `aria-live="polite"` status for success/error. Alias rows have accessible
   names including their spelling and a distinct remove action; no hover-only
   control conveys state.

Add focused React tests for loading a redirected ID, alias validation and API
error preservation, same-type target filtering, keyboard dialog behavior,
confirmed merge navigation, and query invalidation. Add mock-client unit tests
for no duplicate canonical search rows and merge count aggregation.

## Implementation sequence

1. Add focused graph-service tests first in `tests/test_graph.py` for the
   resolution helper, alias lifecycle, same-type constraints, idempotent
   replays, concurrent-key conflict handling, source/target document overlap
   count summing, retained retired sources, and the complete pre/post
   directional `same-topic` impact-set reconciliation. Cover stale incoming
   removal and newly eligible incoming creation, not only outgoing links. Add
   scoped retrieval tests in `tests/test_query_service.py` and document-library
   coverage where appropriate.
2. Implement model fields, the post-`7b8c9d0e1f2a` migration, normalized-key
   backfill, conservative collision reconciliation, and migration upgrade /
   fresh-database tests. Verify database uniqueness/index definitions rather
   than relying solely on ORM validation.
3. Implement the graph service resolver, mutation transactions, orphan policy,
   document-link reconciliation, and ingestion/reprocess integration. Keep
   all mutation logic out of routers and UI.
4. Wire API schemas/routes and HTTP-client methods. Add backend contract tests
   before adding write controls to the UI.
5. Implement CLI and MCP adapters plus their guide updates, explicitly testing
   confirmation refusal and canonical-ID reporting.
6. Implement typed web data-client methods, deterministic mock behavior, Entity
   Detail management UI, and accessibility/browser tests. Do not alter the
   Entity listing into a graph visualization.
7. Run migration upgrade against a fixture containing case/whitespace duplicate
   entities and overlapping mentions, then test fresh install and downgrade
   policy. Run targeted Python tests, web tests, `uv run ruff check`, `npm run
   lint`, `npm run build`, and the existing real-stack E2E harness for entity
   page navigation. Finish with `git diff --check`.

## Deterministic acceptance criteria

1. Seed `OpenAI` and `Open AI` as same-type entities. Merging source into
   destination results in one listed canonical entity, old-ID detail resolution
   metadata, and all source documents visible through the destination, Library
   `entity`, Ask scope, CLI, and MCP.
2. For a document that mentions both entities with counts 2 and 3, the merge
   leaves exactly one destination association with count 5 and no source
   association. Repeating the same merge leaves the count at 5; attempting a
   different destination is 409.
3. Construct a directional regression fixture in which B and A both belong to
   `P`, and a pre-merge `B → A` row is displayed as an incoming link on A. In
   one case the source/destination collapse drops the shared count below two,
   so that stale incoming row is removed; in a second case the collapse makes
   B and A newly share two canonical entities, so a new `B → A` incoming row
   appears on A with the recomputed score/evidence. Assert the reconciler uses
   `P_pre ∪ P_post`, updates every `from ∈ P` row, leaves a proven-unaffected
   `from ∉ P` incoming row intact, and never removes or alters `references`.
   Connected entities update from their derived co-occurrence query without a
   separate entity-edge migration.
4. Adding `Open AI Labs` as an alias leaves all existing mention rows unchanged.
   A later extraction of that spelling links its document to canonical `OpenAI`;
   entity search for the alias returns only `OpenAI`. A conflicting alias is
   rejected and deleting a valid alias stops only future alias resolution.
5. A merge source remains queryable by old ID and visible in its audit history,
   but is absent from normal entity lists and cannot become an orphan-cleanup
   casualty. Reprocessing a document does not erase merge redirects or aliases.
6. The web flow is fully keyboard-operable, reports errors and success to
   assistive technology, and never enables a cross-type or self merge. Existing
   entity browsing, scoped Ask, document chips, and mock mode continue to work.

## Explicit non-goals and rejected alternatives

- No automatic fuzzy/LLM/entity-embedding merge suggestions or background
  merging. They risk false identity claims in a personal corpus; a future
  suggestion-only review queue can use this audit model later.
- No entity renaming separate from aliasing. The selected merge destination is
  the canonical name; correcting that name can be a later, separately audited
  curation action.
- No user-facing undo, bulk merge, cross-type merge, alias chains, alias
  redirects across entities, or destructive deletion of retired source rows.
- No new stored entity-to-entity relationship table and no graph database.
  Co-occurrence is already derived from `DocumentEntity`, and document links
  remain the existing relationship/retrieval materialization.
- No full historical re-extraction merely because an alias is added. Existing
  mentions are evidence as extracted; only an explicit merge rewrites them.
- No expansion from an entity scope into merely connected entities. Canonical
  resolution fixes an identity; relationship-aware retrieval remains governed
  by the existing document-link behavior.

## Approval status

There are no remaining implementation-blocking product questions. This plan
intentionally chooses explicit same-type merges, non-destructive aliases,
source-ID redirects with audit retention, and no v1 undo. Any change to those
choices should be approved as a scope change before implementation.
