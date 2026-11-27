# Rename the knowledge engine to Lucid

Completed at source checkpoint `c2c230ddf5dc4458113b637e256802760296a96d`. The private repository and checkout were renamed, the signed app and new operator bundle were installed, and the original library was restored and validated, including encrypted rows, MCP and native reads. The original runtime was retired after independent backup verification. The active worker is held pending the bank-provider transition. The planning inventory below records the original state and decisions.

**Original planning record.** The original planning task changed only this plan and performed no rename. The later coordinator dispatch task_b3fd573e5dd3 authorized source/build/test implementation after the user's continuation instruction; its scope excludes GitHub changes, publication, live instance changes, active-checkout moves, ignore files and separately owned logo assets.

## Recommended outcome and boundaries

Use **Lucid** for display branding and **lucid** for technical identities. Keep the existing Python/Postgres/pgvector/Procrastinate backend, FastAPI API, MCP stdio surface, React client and Tauri shell. Rename the private personal GitHub repository in place to sharatvisweswara/lucid; distribute only private ghcr.io/sharatvisweswara/lucid-backend and lucid-web images. Do not make the repository public or expand the finance/Plaid roadmap as part of this work.

Implement one coordinated rename, without permanent old-name commands, Python import aliases, dual bootstrap brands or public-user compatibility layers. Preserve the current personal knowledge instance by a bounded, one-time database/configuration move. Reset is an acceptable fallback if that move proves impractical.

The user explicitly confirmed during planning that the previous Lucid finance application is fully deprecated and its data can be overwritten. That resolves the old Lucid local-directory/data collision; it does not require deleting the archived GitHub finance repository. Avoid mixing its files with this project: retire its conflicting local targets deliberately, then install the knowledge engine into clean Lucid locations.

Authorization provenance: during task_e4712ed88406, the user sent this separate, direct user-role message in this worker's chat (the user-message channel, not an Orca coordinator status message):

> you can overwite any existing Lucid data, that app is fully deprecated

This was received after the initial read-only namespace/runtime inventory. It is separate from permission to reset the current knowledge-engine instance if preservation is impractical; the overwrite permission was not inferred from that reset permission. No message ID or timestamp was supplied with the direct message. This instruction permits the proposed treatment of deprecated Lucid data during later approved execution; this task remains planning only.

Two rename review gates remain: approval of this implementation plan, and approval of the actual new logo artwork before replacing derived assets. A separate license/dependency decision and credential clearance gate apply before any later publication. The preservation path below is the recommendation; no further naming or legacy-data decision is needed unless that path fails its checkpoint.

## Evidence and current state

All runtime inspection was read-only. Sensitive files were inspected only for existence, field names, paths and controlled non-secret metadata; no credentials, certificate/key contents, raw personal documents or ciphertext were printed. SQL sessions used default_transaction_read_only=on. Counts are a planning snapshot, not migration acceptance results.

| Surface | Verified observation | Consequence |
|---|---|---|
| Source | 977 tracked files; case-insensitive old-name matches in 484 files before this plan: 103 src, 65 tests, 64 scripts, 106 docs, 84 specs, 29 web, 12 deploy, six src-tauri, two workflows, plus root/config/migrations/lock files | Broad mechanical edits plus a smaller set of identity migrations; do not estimate this as a UI string change |
| GitHub | origin fetch/push git@github.com:sharatvisweswara/hermione.git; API repository ID 1261570740, node R_kgDOSzIKtA; personal owner, private, main default; Pages disabled | Rename this exact repository, retaining ID, history and privacy |
| Destination | GET repos/sharatvisweswara/lucid follows a redirect to the private archived sharatvisweswara/lucid_archive, ID 1214564392; a fully paginated owned-repository listing has no exact lucid repository | Destination appears available, but recheck exact canonical name immediately before rename; reusing lucid replaces the old finance redirect |
| Remote settings | Two active workflows: server-images.yml and package-access-diagnostics.yml; Actions enabled, allowed_actions=all; no repository webhooks, GitHub Releases or Actions secrets returned; variable name HERMIONE_PUBLICATION_ENABLED exists | Update guards/names/URLs and recheck settings after rename; no release updater feed to migrate was discovered |
| GHCR | Personal package-list GET denied with HTTP 403 requiring read:packages; direct GETs for old and proposed backend/web packages returned 404 | Package absence, association and visibility are **unverified**, not established absent; publication must still pass complete authenticated policy preflight |
| Orca/Git checkouts | Current live repo inventory: one non-archived main checkout, totalCount=1, truncated=false, no omitted hosts; Git worktree list agrees | Earlier audit's four worktrees are gone; do not use stale inventory when executing |
| Orca identity | Repo ID 903cc380-dfac-4410-bb9d-50fbd13309ce; project github:sharatvisweswara/hermione; local path /Users/sharat/Projects/hermione | Reconcile filesystem path, canonical remote identity and Orca registration separately |
| Deprecated target | /Users/sharat/Projects/lucid exists and its origin uses the old lucid URL; ~/Library/Application Support/Lucid, Lucid Dev and ~/.config/lucid also exist | User permits replacing deprecated Lucid data; never overlay the two Git checkouts |
| Installed app | ~/Applications/Hermione.app, executable hermione, bundle dev.hermione.desktop, version 0.1.0; arm64, ad hoc signed, no TeamIdentifier | Build/install Lucid.app with a new identifier and valid signature; this is a fresh OS app identity |
| Installed backend | Compose project hermione-walkthrough, four running containers: postgres, api, worker, web; API/web loopback ports 8000/4173; current engine reports Fedora arm64 through Docker-compatible API | Preserve this exact instance, not the development Compose defaults |
| Deployment location | ~/Library/Application Support/Hermione/Walkthrough-2026-11-15, compose.yaml plus compose.teller.yaml; release.env and private operator.env | Source edits do not update the installed deployment; regenerate/copy the installed bundle explicitly |
| Running images | localhost/hermione-teller-backend:5c6c161 for API/worker; localhost/hermione-teller-web:5c6c161; pgvector/pgvector:pg17 | Installed code is older than source main; preserve exact old images for recovery and test the proposed new image |
| Current persistence | hermione-walkthrough_database and hermione-walkthrough_parser-cache; database/user hermione; schema c5e8f2a9b3d6; 245 documents, three streams, two encrypted-secret rows | Preserve the library/key/settings; new names require an actual persistence move |
| Native state | Three hermione_activity_* functions and three triggers exist; periodic table stores hermione.workers.streams.scheduler_tick, reconcile_chat_turns, release_due_snoozes; queued-job query was empty at inspection | An import rename alone strands the scheduler and can leave duplicate Activity triggers |
| Secrets/configuration | operator.env holds the DB password, shared encryption key, model settings, understanding/association configuration and Teller certificate paths; root .env has OpenRouter and Plaid credential field names | Preserve values privately while renaming setting keys and paths; never reprovision over a populated library |
| Providers | API/worker mount ~/Library/Application Support/Hermione/Teller read-only at /run/hermione/teller; certificate.pem and private-key.pem exist | Move/copy the existing approved files and update both host and container paths; do not reenroll accounts |
| Models | Host Ollama GET /api/tags returned hermione-d3-8k:latest, hermione-tev-8k:latest and four hermione-decision-study-* aliases; actual classifier is hermione-d3-8k, embedding nomic-embed-text/768 | Copy app-owned aliases under lucid names; retain exact weights/context and third-party model IDs |
| Health/client | GET /api/bootstrap returns product_name Hermione, backend_version 0.1.0, api_version 2026-06-16; liveness HTTP 200; client.json exists | Change frontend/backend handshake together; retain backend origin/ports where practical |
| Client storage | ~/Library/WebKit/dev.hermione.desktop, ~/Library/Caches/dev.hermione.desktop and ~/Library/Preferences/dev.hermione.desktop.plist exist | New bundle ID changes storage identity; prefer reseeding the origin/settings to copying opaque WebKit databases |

Docs read for this plan: AGENTS.md; docs/vision.md; docs/roadmap.md; docs/ARCHITECTURE.md; architecture/pipeline.md, web-ui.md and remote-mcp.md; guides/dev-setup.md, backend-deployment.md, split-backend-migration.md, api.md, mcp.md, server-release.md, backup-restore.md and orca-orchestration.md; relevant source, deployment and icon derivation code. Some guides describe older implementation limits; use current code and the verified live metadata above for execution, without broad roadmap reconciliation.

## Target identity map

| Current identity | Target | Required treatment |
|---|---|---|
| Hermione / hermione / HERMIONE | Lucid / lucid / LUCID | Case-aware replacement of project-owned active references |
| Python distribution and src/hermione/ | lucid and src/lucid/ | Move package, rewrite imports/patch targets/dynamic import strings, regenerate lock/package metadata |
| hermione, hermione-mcp, hermione-api, hermione-worker, hermione-migrate | lucid, lucid-mcp, lucid-api, lucid-worker, lucid-migrate | Replace all five console entrypoints and their callers |
| HermioneAPIClient | LucidAPIClient | Rename class/type annotations/imports/tests |
| FastAPI Hermione API; bootstrap Hermione | Lucid API; bootstrap Lucid | Coordinated contract change, not a cosmetic-only edit |
| MCP server hermione | lucid | Server identity, instructions and client configuration label |
| hermione-tauri / binary hermione / dev.hermione.desktop | lucid-tauri / lucid / dev.lucid.desktop | Cargo and OS identity; update lock metadata and installed bundle |
| hermione DB/user | lucid DB/user | Fresh isolated target and logical restore, not POSTGRES_* changes against an already initialized volume |
| hermione-walkthrough* resources | lucid-walkthrough* resources | Fresh Compose project/volumes/network, new labels and paths; keep old resources only during bounded rollback window |
| /var/cache/hermione; /run/hermione/teller | /var/cache/lucid; /run/lucid/teller | Update mounts, settings and parser acceptance assertions together |
| HERMIONE_* environment/build/Actions names | LUCID_* | Rename all active settings and consumers; preserve actual sensitive values |
| sharatvisweswara/hermione | sharatvisweswara/lucid | Rename repository in place, then explicitly change remotes, guards, source labels and links |
| hermione-backend / hermione-web GHCR packages | lucid-backend / lucid-web | Separate private registry publication/association actions; do not assume repository rename renames packages |
| ~/Applications/Hermione.app; Start Hermione.command | ~/Applications/Lucid.app; Start Lucid.command | New install and launcher contents; Dock/login items if present |
| ~/Library/Application Support/Hermione; ~/.config/hermione | .../Lucid; ~/.config/lucid | One-time settings/data path move, with deprecated target collision resolved first |
| app-owned hermione-* model aliases | corresponding lucid-* aliases | Copy aliases preserving digest/options, switch configuration, retire old aliases after recovery checkpoint |

Generic names stay generic: /api routes and JSON field names, web/, src-tauri/, postgres service name, tables such as documents/chunks/streams, queue names default/poll/ingest/chat/intelligence, and Procrastinate/Alembic/pgvector's own schema names. Keep provider variables such as DATABASE_URL, LLM_*, EMBEDDING_*, TELLER_*, PRIVACY_* and PLAID_* unless their **values** contain an app-owned name/path.

## Implementation inventory

### Python, API, MCP and application behavior

1. Move the complete src/hermione tree to src/lucid. Update pyproject.toml distribution, wheel package selector and five scripts; src/lucid/__init__.py must resolve importlib.metadata.version("lucid"). Change scripts/decision_eval/pyproject.toml name to lucid-decision-eval. Regenerate root uv.lock and scripts/decision_eval/uv.lock where affected, without opportunistic dependency upgrades.
2. Rewrite imports and dotted strings in all src, tests, migrations, scripts, Taskfile.yml and docs/spec examples. Include unittest.mock/monkeypatch targets, subprocess -m/uvicorn entrypoints, worker import_paths and string-built paths such as scripts/decision_eval/core.py's src/hermione/ingest/streams/triage.py. Check tests/conftest.py database fixtures and all standalone script test entrypoints, not just pytest's default suite.
3. Coordinately change src/lucid/api/app.py title and environment lookups, api/routers/capabilities.py product_name, web/src/data/runtime-context.ts strict product_name check, mocks and onboarding tests. Keep api_version 2026-06-16 if shapes/semantics remain the same; use a new application release version for the rename. Do not weaken bootstrap validation or accept both brands permanently.
4. Rename FastMCP("hermione", ...) in src/lucid/mcp/server.py and its instructions. Current source registers 20 generic tools (document understanding/connections, ingest, document listing/search/chunks/answer, entities/aliases/merge, links and feeds/mailboxes); **no @mcp.resource registration was found**. Keep generic tool names and schemas unchanged. Update advertised server identity, CLI/MCP configuration labels, fixed server executable and log prefixes; do not invent lucid_ tool prefixes or a new HTTP MCP endpoint.
5. scripts/mcp-stdio.sh parses exactly one HERMIONE_PROJECT line and execs /app/.venv/bin/hermione-mcp. Update both to Lucid names, its validation/error text, Docker probes and SSH stdio tests. Docs/guides/mcp.md contains mcpServers.hermione, hermione-server SSH examples and /opt/hermione paths: replace project-owned examples. No matching top-level Hermione MCP entries were found in the sampled current Codex/Claude global configs; re-enumerate actual clients at cutover rather than assuming none exist elsewhere. Change only the relevant entries; do not rewrite unrelated MCP servers.
6. Rebrand chat/prompts.py, llm.py trusted-database text, Activity messages, ingest/acquire.py and ingest/streams/rss.py user agents, streams/setup.py HTTP user agent, Teller browser-page text and CLI help/error text. These affect generated output or outbound client identity.
7. Change config.py's hermione_log_level/hermione_encryption_key fields and all usages to lucid_*. Update secrets.py's key/env-file constant names and validation messages, deployment.py, logging.py and CLI wrappers. The Fernet key bytes remain identical in the preservation path.
8. graph/service.py's hermione:entity:* and hermione:entity-curation:idempotency:* advisory-lock namespaces become lucid:*. associations/policies.py's uuid5 "hermione:association-policy:" prefix becomes lucid:. Quiesce all old writers before using the new namespaces; test retry/deduplication against preserved policy/review records. Existing UUIDs and review IDs remain opaque stable IDs, not strings to recalculate.
9. Update IMAP_KEYRING_PREFIX default hermione/imap. streams/service.py can still resolve legacy secret_ref values through OS keyring; preservation must detect any such live streams and materialize them into the existing encrypted store or explicitly relocate the relevant keyring entry before changing the prefix. Do not copy unrelated deprecated finance credentials. The observed two encrypted rows do not prove there are no legacy refs.
10. scripts/plaid_spike/spike.py has app-owned client_name, generated user_id prefix and ~/Library/Application Support/Hermione/Spikes/Plaid path; index.html carries brand text. Rename these and preserve its encrypted state/key files if the spike is retained. Keep provider-issued Item/account IDs and upstream Plaid/Teller/Privacy names unchanged. No production enrollment, trial request or live-provider changes belong to this rename.

### Web, desktop and persistent preferences

- Rebrand web/index.html, public/loading.html (title/image alt), components/shell/LeftRail.tsx, command-center connector/Teller copy, pages/BackendOnboardingPage.tsx and SettingsPage.tsx, ReaderSettings.tsx, RelatedDocumentsCard.tsx, mocks, fixtures and tests.
- Rename web/e2e/hermione.spec.ts to web/e2e/lucid.spec.ts; update any explicit file selectors. Its generic Apollo fixture story remains, but app-specific Hermione names, fake model IDs and test entities become Lucid.
- In web/package.json/package-lock.json, use lucid-web as root package identity (currently generic "web"); do not rename or update third-party lucide-react. Keep Vite/TanStack route IDs and source types unchanged.
- Replace all project-owned localStorage and change-event keys in data/runtime-context.ts, components/shell/AppShell.tsx, components/inbox/savedViews.ts, pages/libraryPreferences.ts, reader/readerPreferences.ts and theme/theme.runtime.ts:
  backend-origin; rail/detail collapsed/width; saved-inbox-views; library-density; reader-preferences; theme-id, theme, light-theme-id, dark-theme-id; the two hermione:* preference events.
- Preserve preferred theme/reader/layout/saved views using a one-time whitelisted JSON export/import or manually reseed them; no permanent fallback read of old keys is needed. Keep the same 8000/4173 origins where possible. A new Tauri bundle identity will have fresh web storage, so at minimum seed/reselect the saved backend origin. Preference reset is acceptable if opaque WebKit transfer is more effort than reselecting preferences. Tauri documents that the identifier controls the bundle ID and webview data directory, while productName affects platform metadata/install names; treat both as identity changes. [Tauri configuration](https://v2.tauri.app/reference/config/#identifier).
- Change src-tauri/tauri.conf.json productName, window title and identifier to Lucid/dev.lucid.desktop; Cargo.toml package/description/authors/bin; Cargo.lock's local package; build.rs icon source paths; capabilities/default.json description; src/main.rs error text. Keep window label main and existing permissions/opener behavior.
- Current Tauri config builds only an app bundle, no updater plugin, endpoint, updater artifacts, desktop signing service or active sidecar. Do not add auto-update, mobile packaging or resurrect the ignored src-tauri/sidecars/hermione-backend tree. Install the same ad hoc signed arm64 delivery profile initially and verify codesign after rebuild.

### Database, migrations, queues and markers

- Change dev DB, user, password *examples*, healthchecks, named volume and connection strings in docker-compose.yml, .env.example, Taskfile.yml and test fixtures. Change hermione_test, hermione_e2e, hermione_d1_test, source/target_hermione_d4_test and hermione_m4_release_test to lucid equivalents in both provisioning and **destructive-reset guards**. Never run a partially renamed reset harness against the personal instance.
- In deploy/compose.yaml, provision.py, package.py, deploy/lucid, backup/restore and acceptance scripts, update database/user, project and cache defaults and strings used to rewrite test Compose files.
- Keep existing Alembic revision IDs, down_revision graph and filenames stable; none of their filenames contain the old brand. Update their import paths, comments and project-owned SQL identifiers so fresh installs work. Add one new identity-migration revision for existing databases.
- That new revision must drop the three old Activity triggers before their three functions, then install the new lucid_activity_allocate_id/project_run/queue_event functions and lucid_activity_identifier/projection/queue triggers. Coordinate migrations/versions/a6c8d0e2f4b6_activity_journal.py, c9e2f5a8b3d6_understanding_runs.py, src/lucid/activity/native.py and migrate.py's idempotent NATIVE_SQL application. Fresh install and restored old database must each finish with exactly one trigger per purpose. Older migrations import the current NATIVE_SQL; verify upgrade and supported downgrade behavior against that detail.
- Explicit named task IDs (poll_stream, run_chat_turn, run_intelligence_session, release_due_snoozes, etc.) and queue names stay unchanged. scheduler_tick currently has no explicit task name and resolves to hermione.workers.streams.scheduler_tick. Update stored task_name in **both procrastinate_jobs and procrastinate_periodic_defers**, when present, to lucid.workers.streams.scheduler_tick in the one-time migration. Check for other project-owned dotted task names from actual stored state; do not rewrite arbitrary JSON job arguments.
- Preserve task IDs, periodic timestamps and scheduling state; drain/reconcile active jobs before moving. Do not silently truncate queues or reset personal source cursors. There were zero queued jobs at inspection, but the scheduler runs every minute.
- Keep third-party procrastinate_* tables/functions, alembic_version, source-type values, UUIDs, provider external IDs, content hashes and historical evidence markers intact. Rename generated test/evaluation names, multipart boundaries, temp prefixes, brand-derived model aliases and application-owned future markers at their creation sites.
- Check stored application metadata for paths/model aliases needing a targeted update, not a blind text substitution across the database. Original raw/normalized source content and immutable provenance may legitimately mention the previous name; changing those bytes would corrupt source fidelity. Do not re-embed the corpus or rerun extraction merely for a brand change.

### Settings, Docker, registry and release machinery

Every active HERMIONE_* consumer becomes LUCID_* in one change. The tracked inventory contains these suffixes; some exist only in historical docs and should not be reintroduced:
API_HOST, API_PORT, BACKEND_IMAGE, BUNDLE_TEST_BACKEND, BUNDLE_TEST_BACKUP_ONLY, BUNDLE_TEST_BACKUP_SCRIPT, BUNDLE_TEST_WEB, D1_IMAGE, DB_PASSWORD, DB_PORT, DESKTOP_READY, E2E_ALLOW_PRIVATE_URLS, ENCRYPTION_KEY, ENV_FILE, LOG_LEVEL, OLLAMA_E2E, PACKAGE_READ_TOKEN, PLATFORM, POSTGRES_IMAGE, PROJECT, PUBLICATION_ENABLED, REVISION, STREAM_POLL_INTERVAL_SECONDS, VERSION, WEB_IMAGE, WEB_PORT.

Exact owners/callers include .env.example, config.py, secrets.py, api/app.py, Dockerfile, web/Dockerfile, docker-compose.yml, deploy/{compose.yaml,operator.env.example,provision.py,package.py,lucid,verify-publication.py,probe-package-access.py}, .github/workflows/*.yml, scripts/docker/, scripts/backup_restore/, scripts/release_acceptance/, scripts/mcp_remote_tests/, scripts/e2e/ and their tests. Rename setting keys in private operator/release env files with a dotenv-aware one-time transformation; never source them or print their resolved content.

- Rename executable deploy/hermione to deploy/lucid, keeping executable permission and all package/member/checksum references consistent. The installer tar directory hermione-VERSION-PLATFORM becomes lucid-VERSION-PLATFORM.
- Update Docker build ARGs, OCI source labels and future local image tags; keep existing third-party pinned base-image digests and architecture support. Image labels for new builds must refer to github.com/sharatvisweswara/lucid.
- .github/workflows/server-images.yml: update concurrency/artifact names, guard variables, optional package-read secret reference, image paths, package arguments, labels and bundle generation. package-access-diagnostics.yml hardcodes github.repository and owner and must change with the repository name.
- deploy/verify-publication.py and probe-package-access.py hardcode REPOSITORY, PACKAGES, API paths and package validation regexes. Update their tests and retain the personal User owner, exact reviewed SHA, version-collision, complete pagination, private-package and pre/post-publication checks.
- Rename Actions variable HERMIONE_PUBLICATION_ENABLED to LUCID_PUBLICATION_ENABLED and verify its intended value privately; leave publication disabled during preparation. No current Actions secrets were listed. If an old package-read secret is later present, it cannot be read back from GitHub: reenter it privately under LUCID_PACKAGE_READ_TOKEN, never extract it. Do not require new credentials to complete a local-only rename.
- Existing GHCR package/image names are separate resources. Rebuild/publish lucid-backend and lucid-web privately and associate each with the renamed repository, verifying OCI source and package Actions access. Do not simply relabel old bytes whose application imports/config still use the old name. Recheck old/new package collisions with an authorized read:packages credential before publication; the observed 403/404 responses are insufficient.
- No GitHub Releases were found and current workflows upload expiring Actions artifacts rather than create Releases. Use new Lucid artifact names and links for future outputs; inspect retained private artifacts separately. Do not rewrite or republish immutable historical image manifests, tags or checksums. Retain old local images only for the recovery interval, then remove exact old app-owned resources after acceptance.
- Update backup tool's package version lookup, env-key validation, DB user, generated Compose and temp prefixes. Its existing archive format binds image IDs, keys and checksums; do not hand-edit old signed/bound payloads to make the new utility accept them. Retain the old bundle/tool for old-backup recovery and create/verify a new Lucid backup after migration.

### Tracked and ignored paths; documentation

Tracked brand-bearing path moves outside the package are exactly:
- deploy/hermione -> deploy/lucid
- web/assets/hermione-icon-master.svg -> web/assets/lucid-icon-master.svg
- web/assets/hermione-icon-master.png -> web/assets/lucid-icon-master.png
- web/e2e/hermione.spec.ts -> web/e2e/lucid.spec.ts

Also move src/hermione/ -> src/lucid/ and later the checkout /Users/sharat/Projects/hermione -> /Users/sharat/Projects/lucid. Generic directories and platform-standard icon filenames stay unchanged.

Update project-owned branding, live command examples, links and source paths across AGENTS.md, CLAUDE.md, learnings.md, docs/{vision,roadmap,ARCHITECTURE}.md, all current architecture/guides/plans/future docs, relevant docs/history prose, specs and script READMEs. This is a naming correction only: do not change priorities/statuses, claim release acceptance, or rewrite deferred platform decisions.

Important text exceptions:
- Keep git objects, commit SHA references, immutable migration IDs, third-party names/URLs/dependency identities and actual source-document quotations intact.
- Existing references to the **deprecated Lucid finance app** in Teller/Privacy code comments, finance-source plans and history must become “archived Lucid finance app” or “Lucid Archive” where ambiguity would arise; links/source anchors should identify sharatvisweswara/lucid_archive and the original commit, not accidentally point at the new knowledge engine.
- Do not replace the substring lucid inside lucide-react, or rename provider packages/model repositories.
- Rewrite historical *prose* branding/path guidance in the current tree where accurate, but keep captured command outputs, immutable evidence logs/JSON, checksums, prior image IDs and pinned old-tree source paths truthful. A link to an old commit may still need src/hermione at that immutable commit even after the repository URL becomes lucid.
- Record each retained old-name path/string category in an explicit reviewable rename-sweep allowlist, including this transition plan/history. The completion claim is zero unexplained old **active identity**, not falsified evidence or rewritten git history.

Ignored/local inventory materially outside git status:
- Root .env (OpenRouter/Plaid fields), .claude/settings.local.json, .crush.json/.crush database/history, local/ design references and local/email-merge-review snapshots/patches. Preserve authored material; update live path/branding references when owned by this app, and classify frozen snapshots as historical.
- .claude/worktrees/prompt-improvement and prompt-improvement.git form an ignored separate repository/copy, not a live Orca worktree. It has old absolute path/Git links and must be retired as historical or repaired after the parent path move, not treated as active renamed source. Do not rewrite its git history.
- Regenerate .venv (absolute console-script paths/editable install), node_modules where path-bound, web/dist, Python/test/lint caches, src-tauri/target/gen/binaries and obsolete sidecars. Exclude such disposable outputs from the source rename sweep; remove/rebuild stale brand-bearing artifacts after recovery.
- Live personal support tree contains default/.env, desktop/.env, Walkthrough-2026-11-15, Teller, Experiments, Pilots, Spikes and Backfills/active.json. Preserve sensitive configurations and experiment state first; relocate app-owned paths and any active controller references. Inspect controller/process state before resuming; do not restart historical backfills because a path exists.
- Other existing app-owned volumes include hermione_hermione-postgres and hermione-d0-connection_hermione-postgres, plus an old hermione-m4-d3 build-cache volume. They are not the running library. Inventory owners before later deletion; do not migrate them into the live instance by mistake.
- OS WebKit/cache/preference directories and ~/Applications/Start Hermione.command need explicit treatment. Old app/process names, OCI labels, Compose names, model aliases, shell launchers and client registrations will not disappear through a tracked-file replacement.

## Logo direction and review gate

Recommend an editable vector **“clear corner” L**: an ivory geometric L/page corner in a charcoal rounded tile, with one restrained teal light/focus accent at the open upper right. Keep the current quiet palette (#28251D, #F7F6F2, #01696F) so the app remains familiar while the H silhouette is replaced completely. The standalone wordmark is “Lucid”; do not reuse the deprecated finance app's branding by accident.

The existing SVG is genuinely editable vector (rectangles/lines, 1024 viewBox, 694 bytes), not an embedded bitmap; the existing 1024 PNG and prepared Apple icon are visually different framings of an H. Vector is more suitable than image generation here: one source can control geometry, small-size weight, safe area and all exports. No image generation is needed for this plan.

After plan approval:
1. Draw the proposed vector and provide a review sheet at 16, 20, 24, 32, 64, 128, 256 and 1024 px, in a browser tab, sidebar, Dock and monochrome/light/dark settings. At 16 px the mark must read as L without relying on a tiny accent; keep strokes/gaps about two physical pixels or more. Export PNG previews for user review.
2. Obtain artwork approval before replacing canonical assets. Keep wordmark text outside the small app glyph; test square, round/adaptive and macOS masks without double-rounded framing.
3. Use lucid-icon-master.svg as source of truth and derive lucid-icon-master.png. Rework derive-icons.mjs so it regenerates **all** prepared Apple/Android and fallback outputs from approved artwork; replacing the master alone is insufficient because preparedCopies/preparedRgba maps currently copy existing Apple source icons and leave some platforms untouched.
4. Preserve all existing standard filenames/Contents.json/XML mappings while replacing artwork; update aria-label/title/alt strings. Regenerate public/favicon.svg, favicon.png (64), apple-touch-icon.png (180), all 115 tracked src-tauri/icons files, ICNS/ICO and manifests. web/public/icons.svg is a general icon sprite, not the H master: inspect it and preserve unrelated glyphs.
5. Validate deterministic generation and sizes against the asset manifest below; rebuild and visually inspect the installed app icon. Tauri supports generation from a square source, but this repository's custom prepared-asset path needs full reconciliation first. [Tauri app icon guidance](https://v2.tauri.app/develop/icons/).

No alternative direction is necessary unless the user rejects this proposed L direction. The review artifact itself, not a verbal description, is the logo approval gate.

## Ordered execution and checkpoints

### Phase 0 — Approve and freeze the identity map

Review this plan, confirm preservation is the first attempt and the clear-corner L should be drafted. At execution start record HEAD, clean/dirty state, main/origin/main, exact repo ID/privacy, live worktrees/agents, container/image identities, ports, queue activity, volumes and private config locations. Requery package metadata and exact target repository name; do not treat redirected API success as a name collision.

Record a bounded implementation branch/commit checkpoint under the user's personal repository. No unrelated feature, dependency, source-enrollment or visibility changes. Keep all services running through source preparation and isolated validation.

Exit: a reviewed exact replacement map, recovery inventory and no unidentified live writer or target-path collision.

### Phase 1 — Source, identity migration and approved artwork

Make the Python/entrypoint/import, API/MCP/CLI, frontend/preferences, Tauri, Docker/deployment/workflow, docs/spec/test and path changes listed above as one coherent source change. Add the one-time DB identity revision; test fresh and restored schemas. Regenerate locks with existing dependency versions. Draft and review the logo; after approval regenerate every derived icon from the same source.

Prepare a one-time config/preference migration procedure with explicit input/output field maps. The code must use only Lucid identities after cutover. Keep historical evidence exceptions narrow and documented.

Exit: reviewable diff, exact path/name-sweep inventory, approved icon sheet, tests/builds below passing in isolation; no live install changes yet.

### Phase 2 — Build and rehearse the preservation path

Build new local backend/web linux/arm64 images and Lucid.app from the reviewed revision. Record image IDs, source labels, bundle identity and hashes. Use fresh lucid-rename-test resources and synthetic data to rehearse old-schema -> new-schema migration, credentials, queue names, triggers, configured aliases and backup/restore.

Rehearse a separate old-to-new logical restore using an appropriately scoped synthetic fixture first. Keep versions aligned with the installed Postgres 17/pgvector; a rename is not a database-major upgrade.

Exit: isolated bootstrap/API/MCP/web/install/runtime checks pass; safe reset guards reject the personal DB; recovery can boot the old version with old config.

### Phase 3 — Rename GitHub and prepare registry identities

After the local source/rehearsal is approved, rename **repository ID 1261570740**, not the archived finance repository. A concrete execution command is:
~~~sh
gh repo rename lucid --repo sharatvisweswara/hermione --yes
git remote set-url origin git@github.com:sharatvisweswara/lucid.git
~~~
These commands are proposed only and were not run. Verify canonical API full_name, unchanged repository ID, privacy, default branch, branches, Actions settings, variables/secrets and workflows after the rename; verify explicit fetch/push URLs. Update all independent clones and remotes too; registered Git worktrees share the common origin, ignored separate copies may not.

GitHub documents redirects for repository and Git access, but recommends updating remotes; renamed hosted Actions are a redirect exception. Do not depend on redirects for CI or release instructions. Reusing lucid also ends its redirect to lucid_archive, so historical finance references must point directly to the archive. [GitHub repository rename](https://docs.github.com/en/repositories/creating-and-managing-repositories/renaming-a-repository), [CLI command](https://cli.github.com/manual/gh_repo_rename).

Change Actions variable/secret **names** and private-source/package guards together. Run policy and read-only metadata diagnostics against the renamed repo. Only after the separate license/dependency and credential-clearance prerequisites below are satisfied, and if publication is in approved execution scope and package access succeeds, publish new private lucid-backend/lucid-web candidates with a fresh reviewed version, immutable digests, source association and private pull verification. Otherwise local installation can proceed with reviewed local images; report registry publication as blocked without weakening checks or turning packages public.

GitHub treats GHCR images/packages as separately permissioned resources associated with repositories; source labels and Actions access must be verified explicitly. No automatic package rename/redirect is assumed. [GitHub Container registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry).

Exit: correct canonical private repo and origin, new workflow guards, known registry result; no live source polling duplicated.

### Phase 4 — Move the personal instance, preserving it first

Perform a short explicit maintenance window only after phases 1–3 and the live-install checkpoint are approved.

1. Preserve the installed old app/bundle, exact old image IDs, original operator/release config, Teller files, root .env, client/preferences and model alias digests privately. Use the existing verified old backup utility with the **actual** project, both Compose files and operator inputs, or an equivalent reviewed backup procedure. Its strict config/ownership checks can reject drift; do not “fix” it by rotating keys or excluding settings. No costly export was performed during this planning task.
2. Quiesce the old worker/API, MCP processes and other writers after finishing/reconciling active jobs; make the final consistent dump while they remain stopped for cutover. The old backup helper normally resumes services, so explicitly account for that lifecycle rather than accidentally running both versions. Recheck no live external path-based jobs need missing files.
3. Create a fresh lucid-walkthrough project with lucid database/user and lucid-walkthrough_database volume. Restore the trusted Postgres 17 custom-format dump into a precreated lucid DB with no owner/ACL restoration and without --create (which would recreate the old database name). Use the matching pgvector extension/image. Preserve all source IDs, chunks/vectors, review/correction/policy records and connector ciphertext. PostgreSQL supports custom archive restore to a selected target database and suppressing old ownership; use the installed-version tools. [pg_dump 17](https://www.postgresql.org/docs/17/app-pgdump.html), [pg_restore 17](https://www.postgresql.org/docs/17/app-pgrestore.html).
4. Copy the original encryption key and provider/model/association settings to LUCID_* configuration privately; do not run setup in a way that creates a different key. Preserve the password value where practical or consistently configure the new isolated DB password. Copy Teller cert/key to ~/Library/Application Support/Lucid/Teller with owner-only permissions and update the read-only mount to /run/lucid/teller. Preserve current service ports, no new public binding.
5. Copy the parser cache into a new lucid-walkthrough_parser-cache volume while writers are stopped, preserving model-relative layout; adjust XDG_CACHE_HOME/HF_HOME/TORCH_HOME/DOCLING_* paths to /var/cache/lucid. Reusing the old volume via a temporary explicit external name is a possible recovery bridge, but it leaves an old technical identity and is not the final exhaustive rename. Compose supports explicit external names; default project renaming alone would instead select a new empty volume. [Compose volumes](https://docs.docker.com/reference/compose-file/volumes/).
6. Copy the six app-owned Ollama aliases to equivalent lucid-* names and verify model digest/context parity, with no weight download or default-model change; use the model server's supported copy operation. Switch UNDERSTANDING_CLASSIFIER_MODEL and other app-owned model references. Leave nomic-embed-text, llama3.2, NuExtract and upstream model identities alone. Keep old aliases until recovery closes. [Ollama copy operation](https://docs.ollama.com/api/copy).
7. Run the new Lucid migration entrypoint against the restored target **before** starting API/worker: migrate Activity object names and the stored scheduler in both queue tables, then apply current schema/native SQL idempotently. Explicit task/import paths are a persisted boundary: Procrastinate defaults unnamed task names to their full dotted function path. [Procrastinate task API](https://procrastinate.readthedocs.io/en/stable/reference.html#procrastinate.App.task).
8. Compare row counts/checksums/invariants to the maintenance snapshot, and verify all encrypted rows decrypt in a separate new worker without printing plaintext. Verify saved source cursors and disabled/enabled state, policy cohort/confirmations/vetoes, model/embedding dimensions and exact-once Activity behavior. Test first against isolated fixtures; do not automatically poll every real source as a rename smoke test.
9. Start the Lucid target and new web client; verify readiness and one approved bounded runtime flow. Install ~/Applications/Lucid.app and Start Lucid.command, point the CLI at the unchanged origin, and seed/reselect app preferences. Retire the deprecated finance app's conflicting local support/config data before writing this project's Lucid data, as the user allowed; never merge their databases or keychains.
10. Start only the new worker when it is safe to resume existing schedules. Keep the old services stopped. Preserve a new verified Lucid backup and record the actual new volume/database/key/config linkage.

This path uses storage for one extra database copy and a short downtime window; it avoids in-place role/database/volume surgery and keeps a direct recovery source.

**Reset fallback:** if backup validation, logical restore, crypto/state migration or old deployment drift makes preservation impractical at the rehearsal checkpoint, report the specific failure with the ready reset procedure. A fresh lucid-walkthrough database/volume avoids all old DB-state migration and loses the current library, summaries, corrections, chat, streams/cursors and ciphertext. Preserve provider settings/key/certificates and model caches where useful, then reconnect streams/reingest only through normal deliberate setup; do not copy the deprecated finance corpus. The user permits a reset if impractical, but record this tradeoff and the actual choice before performing it. No permanent compatibility implementation is needed for either route.

Exit: new instance healthy, old instance stopped/recoverable, no unintended source action, user can open Lucid and find the preserved corpus (or has an explicit recorded reset outcome).

### Phase 5 — Local checkout, Orca and old-name retirement

Move the main checkout last, when no running agent/build/service depends on its working directory. Retire the replaceable deprecated /Users/sharat/Projects/lucid target, then move this checkout there rather than merging trees. Recreate path-bound .venv/entrypoints and relevant caches. Re-enumerate registered worktrees at that moment; if any exist, relocate them with supported Git operations and repair links rather than moving directories blindly.

Use the live /Applications/Orca.app/Contents/Resources/bin/orca skill/help during execution. Its current repo set command has no path/name-rename flag. Do not invent one or edit Orca's internal database. Reconcile/reopen or register /Users/sharat/Projects/lucid with the supported app/CLI, verify github:sharatvisweswara/lucid identity, prevent duplicate registration with the old deprecated finance repo, then hide/retire the obsolete entry through supported UI. repo add can register the new path, but automatic preservation of the old ID/chats is not established; retain required chat/workspace state before removal. The current coordinator/worker cannot safely move its own active checkout mid-turn; make this a final explicit handoff/reopen step.

Update local launchers, MCP configs/SSH examples or actual configured aliases, client configs, scripts referencing the source tree, Dock/login shortcuts if present and any approved active experiment controllers. Remove/regenerate old build outputs and obsolete sidecars. After the recovery interval, remove exact old app-owned containers/volumes/images/aliases/support folders or retain them only as deliberately named historical recovery artifacts outside the active installation. No broad Docker prune, whole-keychain deletion or unrelated home-directory search-and-replace.

Exit: the active app, repo/Orca registration, code/package imports, server resources, model aliases, launchers and icon assets all use Lucid; only documented historical/third-party exceptions remain.

## Verification matrix

Run these during implementation, not during this planning task. Save the final active-reference allowlist and executed acceptance evidence under docs/history/lucid-rename-acceptance-YYYY-MM-DD.md when complete, and move this finished plan to history only after verification. Use isolated resources for destructive checks and never run tests against the personal database.

| Layer | Meaningful checks and acceptance |
|---|---|
| Source/package | rg/git grep case-insensitive active-name and filename sweep; no unresolved old imports/dynamic paths; build/install wheel in fresh env; import lucid and resolve distribution version; all five lucid entrypoints --help/start smoke as appropriate; old entrypoints absent from fresh install |
| Python | task check; task test:db against lucid_test; standalone deploy and script test suites not covered by default pytest; confirm mock patch paths changed, no dependency drift |
| Migrations | Fresh empty DB to head and restored old schema to new head; two successive lucid-migrate runs; new revision graph intact; exactly three Lucid functions/triggers with no old duplicates; enqueue one job and observe one Activity transition |
| Queue/state | Old scheduler job/periodic fixture translated once; new scheduler runs after restart; explicit generic task IDs unchanged; pending/retry/reconcile behavior works; source cursor and review/idempotency preservation |
| Credentials/settings | Valid/invalid new env names; old-only config does not silently become a fresh empty instance; preserved key decrypts all old secret rows in separate API/worker; repeated setup preserves key; wrong key fails safely; no secret in frontend/build logs/plan |
| Web | npm test, lint, TypeScript and HTTP/mock production builds; onboarding/bootstrap strict Lucid validation, saved-origin/reload and endpoint-switch isolation; migrated or freshly selected theme/reader/layout/saved views; connector text and accessible labels |
| End to end | Renamed task e2e reset guard accepts only lucid_e2e; real API/worker/web deterministic note/URL/file/RSS, retry/quarantine/archive, search/citations, preference reload and source setup fixtures; check no calls to personal providers |
| Runtime/retrieval | /api/health/live, /api/health/ready, /api/bootstrap, /docs/OpenAPI title; CLI endpoint/library/query; one bounded approved synthetic ingest reaches ready; vector + FTS/RRF retrieval and cited answer; generic understanding/confirmed links unaffected |
| MCP | tests/scripts/mcp_remote_tests renamed import/launcher fixtures; initialize shows lucid identity; tools/list has same 20 generic tools and unchanged schemas; verify resources/list behavior remains unchanged; list/search/document retrieval over local/SSH stdio, stdout protocol clean and disconnect cleanup |
| Docker/install | Build backend/web linux/arm64 with frozen locks; deploy policy/cold-install/bundle checks and release acceptance harness; no old source mounts or unintended ports; valid new Compose config; source-free install; migration failure leaves apps stopped; restart preserves DB/key/cache |
| Desktop | Cargo check/build and Tauri app build; Info.plist Lucid/dev.lucid.desktop/lucid executable; codesign verification; native launch/relaunch against target backend, external-link/Teller handoff and settings; stopping desktop does not stop backend |
| Logo | Every manifest asset regenerated, PNG dimensions/channels, SVG accessible name, ICNS/ICO frame inspection; no residual H glyph/old master paths; favicon 16/32 legible, Safari/browser tab, light/dark, macOS Dock/Finder/launcher, round/adaptive masks and transparent margins; second generation no unexplained diff |
| GitHub/registry | Same repository ID, personal owner/private/default, correct canonical URLs and all clone remotes; renamed workflow guards/artifact names; metadata policy fails closed; if publishing, private package visibility/source/Actions access, digest-pinned private pull and source label verified |
| Personal acceptance | Maintenance-snapshot counts and logical invariants match; origin/model/key/config preserved; current user can open Lucid and read/search existing content; only new scheduler/poller owns sources; new backup verified; recovery source retained until sign-off |

The installed source/app dates differ, so compare behavior against the **actual installed image** and the reviewed target, not just latest source tests. Keep known model-quality/provider/release limitations from the roadmap; this rename must not claim those are fixed.

## Recovery and completion

Checkpoints:
1. Before code: recorded original revision, runtime/image/config identities; no service changes.
2. Before remote rename: green isolated source/logo build and explicit plan approval; repository ID/name collision verified.
3. Before live maintenance: private consistent backup/key/config and old executable images available.
4. Before source polling resumes: migration, decrypt, bootstrap, queue/trigger and corpus invariants pass.
5. Before old resources retire: user acceptance and new Lucid backup/recovery validation.

If code/build fails, keep the old instance untouched. If the new target fails before acceptance, stop only new Lucid applications, repoint/relaunch the retained old app/deployment with original config/database/images and preserve the failed target for diagnosis. Do not run old code against the migrated new schema. A GitHub name rollback is a separate explicit action and may be blocked by later name reuse; local runtime recovery does not require it. Once accepted new writes occur, reverting to the old snapshot loses those writes, so decide recovery before restarting old source polling.

Scope: roughly 400–500 text-bearing files, package/path moves, one focused state migration, 115 platform icon files plus web assets, local/remote deployment changes and validation. The mechanical source/docs sweep is the largest diff; the smaller database/queue migration and personal-instance rehearsal carry the highest integration risk. Logo approval gates icon generation; source and approved icons gate complete builds; migration/recovery rehearsal gates live cutover; accepted cutover gates final local-path/Orca relocation and old-resource retirement. Registry access and license/credential clearance are separate publication dependencies. Build/cache state, restoration findings and Orca relocation support determine elapsed effort, so this plan makes no fixed calendar-duration promise.

Material unknowns: authenticated GHCR inventory/association and name collisions; package-read credentials; exact personal preference export effort; legacy keyring refs; actual active jobs/writers at maintenance time; full backup preflight against current deployment drift; and whether Orca preserves the existing project/chat IDs on relocation. Resolve each at its phase checkpoint, using the reset/reseed/local-image paths where appropriate rather than adding compatibility infrastructure.

Necessary rename review: approve this plan; approve the concrete logo preview at the later artwork gate. License selection remains an independent unresolved user decision for publication, not a rename implementation decision. Overwriting deprecated Lucid data is already allowed, and preservation-first/reset-if-impractical follows the user's stated preference. No further rename work was executed by this planning task.

## Separate prerequisites before publication

The coordinator's completed license research at /private/tmp/hermione-license-recommendation.md has **not selected a license**. PolyForm Noncommercial 1.0.0 is conditional on the user's intended permitted-use scope; this rename plan neither chooses it nor resolves distribution terms. That research flags the direct in-process aioimaplib 2.0.1 GPL-3.0 dependency (pyproject.toml, uv.lock and ingest/streams/imap.py) as a material compatibility concern for noncommercial-only distribution. Resolve dependency/license clearance and appropriate third-party notices in separate authorized work before distribution; do not replace dependencies or install a license during this planning task.

The user's intended later public-repository step is their own action, **after rename, licensing and secret clearance**. No worker may change repository visibility. Keep the renamed repository private and all chosen GHCR distribution private unless a separate explicit policy change is approved; public source visibility would not itself authorize public image packages.

A credential audit is concurrently underway. Integrate its findings without exposing secret values, and run a **fresh final scan after the rename** over the final staged/current tree, relevant retained git history, generated wheel/source archive, desktop bundle, frontend assets, images, release/install artifacts and workflow configuration. A clean pre-rename scan does not certify newly generated assets or packaging. Handle any required history cleanup, revocation/rotation or artifact exclusion as separate credential-audit work, then verify the final reviewed revision again. Never put provider keys/operator.env/certificates/private runtime backups into the plan, git or public outputs.

Publication checkpoint: named license selected by the user, dependency/asset clearance completed, final credential report tied to the post-rename revision/artifacts, current GitHub/GHCR policy checks green, and the user personally deciding whether to make the repository public. Repository naming and private local installation can proceed without resolving the unrelated distribution policy.

## Icon asset manifest

This is the complete tracked current platform asset inventory. Regenerate these outputs from the approved new vector while keeping platform-standard relative names and manifest relationships. Dimensions below were read from PNG headers; non-PNG entries are manifests/vector/containers. No icon asset was modified during planning.


| Current tracked path | Current dimensions / role |
|---|---|
| src-tauri/icons/128x128.png | 128 × 128 px |
| src-tauri/icons/128x128@2x.png | 256 × 256 px |
| src-tauri/icons/32x32.png | 32 × 32 px |
| src-tauri/icons/64x64.png | 64 × 64 px |
| src-tauri/icons/Square107x107Logo.png | 107 × 107 px |
| src-tauri/icons/Square142x142Logo.png | 142 × 142 px |
| src-tauri/icons/Square150x150Logo.png | 150 × 150 px |
| src-tauri/icons/Square284x284Logo.png | 284 × 284 px |
| src-tauri/icons/Square30x30Logo.png | 30 × 30 px |
| src-tauri/icons/Square310x310Logo.png | 310 × 310 px |
| src-tauri/icons/Square44x44Logo.png | 44 × 44 px |
| src-tauri/icons/Square71x71Logo.png | 71 × 71 px |
| src-tauri/icons/Square89x89Logo.png | 89 × 89 px |
| src-tauri/icons/StoreLogo.png | 50 × 50 px |
| src-tauri/icons/android/drawable/ic_launcher_background.xml | Android adaptive/background manifest; retain mappings |
| src-tauri/icons/android/mipmap-anydpi-v26/ic_launcher.xml | Android adaptive/background manifest; retain mappings |
| src-tauri/icons/android/mipmap-anydpi-v26/ic_launcher_round.xml | Android adaptive/background manifest; retain mappings |
| src-tauri/icons/android/mipmap-hdpi/ic_launcher.png | 72 × 72 px |
| src-tauri/icons/android/mipmap-hdpi/ic_launcher_foreground.png | 162 × 162 px |
| src-tauri/icons/android/mipmap-hdpi/ic_launcher_round.png | 72 × 72 px |
| src-tauri/icons/android/mipmap-mdpi/ic_launcher.png | 48 × 48 px |
| src-tauri/icons/android/mipmap-mdpi/ic_launcher_foreground.png | 108 × 108 px |
| src-tauri/icons/android/mipmap-mdpi/ic_launcher_round.png | 48 × 48 px |
| src-tauri/icons/android/mipmap-xhdpi/ic_launcher.png | 96 × 96 px |
| src-tauri/icons/android/mipmap-xhdpi/ic_launcher_foreground.png | 216 × 216 px |
| src-tauri/icons/android/mipmap-xhdpi/ic_launcher_round.png | 96 × 96 px |
| src-tauri/icons/android/mipmap-xxhdpi/ic_launcher.png | 144 × 144 px |
| src-tauri/icons/android/mipmap-xxhdpi/ic_launcher_foreground.png | 324 × 324 px |
| src-tauri/icons/android/mipmap-xxhdpi/ic_launcher_round.png | 144 × 144 px |
| src-tauri/icons/android/mipmap-xxxhdpi/ic_launcher.png | 192 × 192 px |
| src-tauri/icons/android/mipmap-xxxhdpi/ic_launcher_foreground.png | 432 × 432 px |
| src-tauri/icons/android/mipmap-xxxhdpi/ic_launcher_round.png | 192 × 192 px |
| src-tauri/icons/android/playstore-icon.png | 512 × 512 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/Contents.json | Apple asset catalog manifest; retain mappings |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-ios-1024x1024.png | 1024 × 1024 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-ios-20x20@2x.png | 40 × 40 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-ios-20x20@3x.png | 60 × 60 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-ios-29x29@2x.png | 58 × 58 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-ios-29x29@3x.png | 87 × 87 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-ios-38x38@2x.png | 76 × 76 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-ios-38x38@3x.png | 114 × 114 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-ios-40x40@2x.png | 80 × 80 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-ios-40x40@3x.png | 120 × 120 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-ios-60x60@2x.png | 120 × 120 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-ios-60x60@3x.png | 180 × 180 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-ios-64x64@2x.png | 128 × 128 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-ios-64x64@3x.png | 192 × 192 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-ios-68x68@2x.png | 136 × 136 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-ios-76x76@2x.png | 152 × 152 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-ios-83.5x83.5@2x.png | 167 × 167 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-mac-128x128.png | 128 × 128 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-mac-128x128@2x.png | 256 × 256 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-mac-16x16.png | 16 × 16 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-mac-16x16@2x.png | 32 × 32 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-mac-256x256.png | 256 × 256 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-mac-256x256@2x.png | 512 × 512 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-mac-32x32.png | 32 × 32 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-mac-32x32@2x.png | 64 × 64 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-mac-512x512.png | 512 × 512 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-mac-512x512@2x.png | 1024 × 1024 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-1024x1024.png | 1024 × 1024 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-108x108@2x.png | 216 × 216 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-117x117@2x.png | 234 × 234 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-129x129@2x.png | 258 × 258 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-22x22@2x.png | 44 × 44 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-24x24@2x.png | 48 × 48 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-27.5x27.5@2x.png | 55 × 55 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-29x29@2x.png | 58 × 58 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-30x30@2x.png | 60 × 60 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-32x32@2x.png | 64 × 64 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-33x33@2x.png | 66 × 66 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-40x40@2x.png | 80 × 80 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-43.5x43.5@2x.png | 87 × 87 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-44x44@2x.png | 88 × 88 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-46x46@2x.png | 92 × 92 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-50x50@2x.png | 100 × 100 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-51x51@2x.png | 102 × 102 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-54x54@2x.png | 108 × 108 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-86x86@2x.png | 172 × 172 px |
| src-tauri/icons/apple-devices/AppIcon.appiconset/icon-watchos-98x98@2x.png | 196 × 196 px |
| src-tauri/icons/apple-devices/Messages Icon.stickersiconset/Contents.json | Apple asset catalog manifest; retain mappings |
| src-tauri/icons/apple-devices/Messages Icon.stickersiconset/icon-ios-1024x768.png | 1024 × 768 px |
| src-tauri/icons/apple-devices/Messages Icon.stickersiconset/icon-ios-27x20@2x.png | 54 × 40 px |
| src-tauri/icons/apple-devices/Messages Icon.stickersiconset/icon-ios-27x20@3x.png | 81 × 60 px |
| src-tauri/icons/apple-devices/Messages Icon.stickersiconset/icon-ios-32x24@2x.png | 64 × 48 px |
| src-tauri/icons/apple-devices/Messages Icon.stickersiconset/icon-ios-32x24@3x.png | 96 × 72 px |
| src-tauri/icons/apple-devices/Messages Icon.stickersiconset/icon-ios-marketing-1024x1024.png | 1024 × 1024 px |
| src-tauri/icons/apple-devices/Messages Icon.stickersiconset/icon-ipad-29x29@2x.png | 58 × 58 px |
| src-tauri/icons/apple-devices/Messages Icon.stickersiconset/icon-ipad-67x50@2x.png | 134 × 100 px |
| src-tauri/icons/apple-devices/Messages Icon.stickersiconset/icon-ipad-74x55@2x.png | 148 × 110 px |
| src-tauri/icons/apple-devices/Messages Icon.stickersiconset/icon-iphone-29x29@2x.png | 58 × 58 px |
| src-tauri/icons/apple-devices/Messages Icon.stickersiconset/icon-iphone-29x29@3x.png | 87 × 87 px |
| src-tauri/icons/apple-devices/Messages Icon.stickersiconset/icon-iphone-60x45@2x.png | 120 × 90 px |
| src-tauri/icons/apple-devices/Messages Icon.stickersiconset/icon-iphone-60x45@3x.png | 180 × 135 px |
| src-tauri/icons/icon.icns | ICNS current frame sizes: 32, 64, 128, 256, 512, 1024 px; include 16 px in regenerated desktop set |
| src-tauri/icons/icon.ico | ICO frames: 16, 24, 32, 48, 64, 128, 256 px |
| src-tauri/icons/icon.png | 512 × 512 px |
| src-tauri/icons/ios/AppIcon-20x20@1x.png | 20 × 20 px |
| src-tauri/icons/ios/AppIcon-20x20@2x-1.png | 40 × 40 px |
| src-tauri/icons/ios/AppIcon-20x20@2x.png | 40 × 40 px |
| src-tauri/icons/ios/AppIcon-20x20@3x.png | 60 × 60 px |
| src-tauri/icons/ios/AppIcon-29x29@1x.png | 29 × 29 px |
| src-tauri/icons/ios/AppIcon-29x29@2x-1.png | 58 × 58 px |
| src-tauri/icons/ios/AppIcon-29x29@2x.png | 58 × 58 px |
| src-tauri/icons/ios/AppIcon-29x29@3x.png | 87 × 87 px |
| src-tauri/icons/ios/AppIcon-40x40@1x.png | 40 × 40 px |
| src-tauri/icons/ios/AppIcon-40x40@2x-1.png | 80 × 80 px |
| src-tauri/icons/ios/AppIcon-40x40@2x.png | 80 × 80 px |
| src-tauri/icons/ios/AppIcon-40x40@3x.png | 120 × 120 px |
| src-tauri/icons/ios/AppIcon-512@2x.png | 1024 × 1024 px |
| src-tauri/icons/ios/AppIcon-60x60@2x.png | 120 × 120 px |
| src-tauri/icons/ios/AppIcon-60x60@3x.png | 180 × 180 px |
| src-tauri/icons/ios/AppIcon-76x76@1x.png | 76 × 76 px |
| src-tauri/icons/ios/AppIcon-76x76@2x.png | 152 × 152 px |
| src-tauri/icons/ios/AppIcon-83.5x83.5@2x.png | 167 × 167 px |
| web/assets/hermione-icon-master.png | 1024 × 1024 px |
| web/assets/hermione-icon-master.svg | SVG viewBox 0 0 1024 1024 |
| web/public/apple-touch-icon.png | 180 × 180 px |
| web/public/favicon.png | 64 × 64 px |
| web/public/favicon.svg | SVG viewBox 0 0 1024 1024 |

Manifest contains 115 src-tauri/icons entries plus five canonical/web assets. The icon sprite web/public/icons.svg is separately reviewed as described above. Preserve standard naming and adapt each export to its platform mask/safe area; matching dimensions alone is not visual acceptance.

Planning evidence completed at 2026-11-27T01:05:31.672156+00:00. Only this plan artifact was written by the rename-planning worker.

## Source-phase progress (2026-11-26 Pacific)

The source package, entrypoints, active API/MCP/web/Tauri identities, deployment scripts, tests and project-owned documentation now use Lucid 0.1.1. Revision d6f9a2c5e8b1 migrates old Activity objects and the stored scheduler identity without replacing corpus or queue data, with fresh/old-install/idempotency/conflict/downgrade coverage. Development ports default to loopback. Approved canonical icons are integrated into locally built web images and an ad hoc signed Lucid.app; neither was published or installed. The final isolated Python suite passed 1,171 tests, browser unit tests passed 271 and the five e2e workflows passed. Validation and the exact historical/transition old-name allowlist are retained under local/project-transition/implementation/source-implementation-report.md and remaining-old-references.json. No commit, GitHub rename, publication, license installation, live database/config/model change or active-checkout relocation was performed by this source worker. Independent review, installed-app acceptance and live cutover remain coordinator work. A config-test output exposure was reported separately to the coordinator/security worker; sanitizing local logs does not resolve the original transcript or credential-rotation action. A user-confirmed Podman VM crash interrupted one rerun and left personal containers stopped; only isolated synthetic resources were recreated for the successful final validation.
