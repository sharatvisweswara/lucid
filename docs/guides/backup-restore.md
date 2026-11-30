# Private backup and isolated restore baseline

The standalone utilities in `scripts/backup_restore/` back up the D1 Compose
server and restore into a new, isolated project. This baseline is verified with
a locally built image. Published release installation, versioned upgrades,
and migration-failure recovery acceptance still depend on D3; this guide does
not establish those outcomes.

Requirements: Python 3.11+ on the operator host, Docker Compose v2.24.4+, the
already installed backend image, and the matching local Postgres/pgvector
image. No Python dependencies are installed on the host and no image is built
or pulled by these utilities. Both source `api` and `worker` containers must
have been created, with the selected backend image. Run as the owner of the
operator env file, using its original UID and primary GID.
Backup rejects an operator file whose group differs from the invoking primary
GID before contacting Docker or stopping services. Change that file's group
with `chgrp`, or invoke backup with its group as your primary GID, then use the
same UID/GID for restore.

## Contents and privacy

A backup is an uncompressed tar with exactly four regular files:

| Component | Contents |
| --- | --- |
| `database.dump` | Consistent Postgres custom-format dump: corpus, raw bytes, normalized/canonical content, summaries, vectors, graph links, connector ciphertext, chat/citations, and queue/schema state. Database roles/ACLs are intentionally replaced by the fresh target's owner. |
| `operator.env` | The exact operator file, including the matching encryption key, configured endpoints/model names, and sensitive provider/OAuth configuration. |
| `deployment.json` | Resolved source Compose configuration, for private provenance only. It may contain credentials. Restore never executes it. |
| `manifest.json` | Format version, SHA-256 checksums, schema revision, app version, backend/Postgres image IDs, Postgres version, operator UID/GID, and an encrypted binding of the key to all payload checksums. |

Archives/files are mode 0600; staging and restore directories are mode 0700.
The utilities require the operator's original UID/GID at restore rather than
silently assigning secret files to another account. On a replacement host,
provision that UID/GID first. Files are created by that operator; database
files remain owned by Postgres inside its dedicated Docker volume. These
utilities neither rotate the key nor change source file ownership.

The tar contains plaintext configuration and the encryption key. Store it on
private encrypted storage and protect off-host copies with the same policy.
Checksums detect damaged or missing components; they are not a signature from
an independent trusted party. Restore only backups you trust: a Postgres dump
can contain executable SQL. Keep an independent checksum/retention record.
Do not print the env, tar contents, resolved Compose config, or Docker inspect
output into tickets or logs. Utility subprocess output is captured and failures
are sanitized, including crypto errors.

Model weights, Ollama caches, Hugging Face/Docling caches, build caches,
containers, and Postgres volume files are excluded. Recreate those caches
separately with the recorded model configuration and compatible images. Legacy
queue jobs referring to external file paths are not self-contained: cancel or
finish them before backup, or separately preserve those files. API file ingest
stores original bytes in Postgres and is included.

## Back up the existing server

Choose an unused archive path on a private filesystem. Use the actual existing
Compose project name, files (repeat `--compose-file` for overrides), database,
and a trusted local image tag or ID matching both source backend containers.
`LUCID_ENV_FILE` must select the same file used by your Compose deployment.
All application settings must be represented in that operator file; database
URLs are the only Settings value allowed to differ in the source containers.
The utility compares the file with both containers' effective Settings and
checks that every stored connector ciphertext decrypts with its key. Put any
other Settings overrides into the operator file and recreate the source
containers before backup. Env interpolation (`${...}`) is rejected; persist
literal settings rather than references to a host's shell environment.
Known complex Settings values are decoded as JSON before application type
validation, for both the operator file and inspected container environment.
For example, `CORS_ORIGINS='["http://127.0.0.1:4173"]'` is a JSON array of
strings; malformed JSON or a different shape fails without falling back to
defaults. Scalar settings such as API keys remain literal strings, and unknown
environment hooks are excluded. The generated restore environment retains JSON
for complex values so subsequent app startup and backup/restore use the same
validated settings.

```sh
export LUCID_ENV_FILE=/absolute/private/lucid.env
python3 scripts/backup_restore/backup_restore.py backup \
  --project YOUR_EXISTING_PROJECT \
  --compose-file /absolute/deployment/docker-compose.yml \
  --env "$LUCID_ENV_FILE" \
  --database lucid \
  --image YOUR_INSTALLED_BACKEND_IMAGE \
  --archive /absolute/private/library-2026-11-14.tar
```

The source Postgres must already be running. The utility records which services
are running. It first stops the interactive Chat, scheduled AI and scoped Plaid workers, allowing
up to 660 seconds to finish their work. It then stops the active API and
ordinary worker with a 60-second grace period. Stop external writers,
migrations, CLI ingestion and any other queue workers before the backup and
keep them stopped until it finishes. The utility checks for remaining database
clients before taking the dump. It then uses `pg_dump`'s consistent
snapshot while application writes are quiesced. `web` need not stop because
it cannot write directly to Postgres. No model or source request is made.

Normal success, command failure, SIGINT, and SIGTERM attempt to restart exactly
the source API and managed worker services that were running before the backup. Services
that were already stopped stay stopped. The archive is published atomically
without replacing an existing path. A failed dump/key check creates no final
archive and removes private staging files. If restarting the source fails, the
command exits nonzero; inspect service status and start the affected original
services explicitly. A fully published archive may still be valid in that case.

SIGKILL, host power loss, or a Docker daemon failure cannot run cleanup code.
After such an interruption, check source API/worker status and resume them
explicitly. Remove only the utility's known `.lucid-backup-*` or
`.backup-*` staging files after confirming no backup process is using them.
Never remove library volumes as part of backup recovery.

## Restore into an explicitly fresh isolated target

Copy the trusted archive and compatible images to the replacement host through
your private storage/distribution path. Keep the original server untouched.
Select the exact app and Postgres image IDs recorded in the backup; the
baseline refuses a changed image rather than guessing schema compatibility.
The default Postgres image selection is the locally installed
`pgvector/pgvector:pg17`; `--postgres-image` may select a matching local ID.
No original database connection, host path, or source Compose file is needed.

The target directory must not exist. Choose a new Compose project name that
is unused by any container (including stopped containers), network, or volume;
name collisions are rejected even for unlabeled resources. Reserve that name
for this restore while it runs. The explicit isolation flag is required:

```sh
python3 scripts/backup_restore/backup_restore.py restore \
  --archive /absolute/private/library-2026-11-14.tar \
  --project lucid-restore-20261114-review \
  --database lucid_restored \
  --image YOUR_MATCHING_BACKEND_IMAGE \
  --postgres-image YOUR_MATCHING_POSTGRES_IMAGE \
  --target /absolute/private/lucid-restored \
  --isolated-fresh-target
```

Before creating the target directory or target Docker resources, restore
validates the exact allowlisted archive members, types, private modes,
checksums, operator ownership, image compatibility, and key binding. Missing,
duplicate, unexpected, traversal, absolute-path, symlink, and hard-link members
are refused. The env is parsed as data, never shell-sourced or evaluated. Only known
application Settings enter the generated container environment; arbitrary env
keys such as interpreter hooks are not injected, and literal dollar signs are
escaped against Compose interpolation. The exact original env remains a private
archive/provenance file.

Restore generates its own known `compose.json`: an internal-only network, no
published ports, a new named Postgres volume/password, and explicit trusted
image IDs/commands. Archived Compose paths, mounts, images, hooks, and commands
are never executed. The source database URL is overridden with the new local
service/database, and the API bind address is explicitly set inside the isolated
container. Only Postgres is started. `pg_restore` runs with
`--single-transaction --exit-on-error`, then schema and connector decryption
are checked and interrupted work is reconciled transactionally. No Alembic
migration or schema downgrade is run.
Validated payload files are copied into the private target with a bounded
1 MiB buffer; the database dump is also streamed to `pg_restore` rather than
loaded into host memory.

On failure after allocation, the utility removes only its new project's
containers/network/volume and new private directory. If that cleanup itself
fails, the directory is retained with a clear nonzero error; use its generated
Compose file to inspect and clean up only that project. It never deletes an
existing target or the source project. On SIGKILL/power loss, inspect the new
project and explicitly remove it before retrying under a fresh name/directory.

## Interrupted and pending work before resume

Successful restore leaves API and worker stopped, with Postgres running. The
archive remains an unchanged snapshot; only the new restored database receives
these recovery transitions:

| Restored state | Recovery behavior |
| --- | --- |
| Queue `todo` | Preserved with original arguments, schedule, attempts, locks, and identifiers. It runs only when an appropriate worker is explicitly started. |
| Queue `doing` / legacy `aborting` | Marked `failed`; worker assignment and abort flag cleared. Old worker registrations are removed. No automatic replay of potentially completed external effects. |
| Documents `processing` | Marked `failed` with a recovery message; raw/canonical/normalized data is retained. Review and reprocess explicitly. |
| Ask/search sessions `processing` | Marked `failed`; rerun explicitly. |
| Chat `running` / `cancel_requested` | Turn, assistant message, and conversation marked `failed`; `backup_interrupted` and a sequenced failure event are recorded. Persisted draft/events/citations remain available; in-memory tokens and the old SSE connection cannot be recovered. Review and retry explicitly. |
| Scheduled AI definitions | Paused, with their next occurrence cleared. Review each definition and use **Resume** to schedule its next future occurrence. |
| Queued or running scheduled AI runs | Marked interrupted. Pending scheduled tasks are cancelled. A request already sent to the model has an uncertain outcome. Review its history before explicitly retrying. |
| Queued turns in scheduled conversations | Marked failed with a recovery event. Review and retry explicitly. |
| Other queued chat / pending documents | Preserved. Existing application deadline/reconciliation rules apply when workers resume; an overdue queued chat may expire. |

Review failed jobs and source-side effects before manually retrying through the
normal application paths. A snapshot cannot establish exactly-once effects
against an external system. Pending source polls can run immediately after
resume, so inspect/disable connectors and review queued arguments first. The
isolated network deliberately prevents external source/provider connections.

Inspect the fresh library and decrypt a synthetic or approved connector from a
separate target worker before promotion. Keep the original server quiesced
when switching ownership of source polling. To resume within isolation after
review, use the generated file and explicit project:

```sh
docker compose -p lucid-restore-20261114-review \
  -f /absolute/private/lucid-restored/compose.json up -d --no-build api worker
```

The generated target has no published client endpoint or external model access.
Promotion to a serving deployment requires a separately reviewed deployment
configuration, private access boundary, and reachable approved model endpoints.
That supported release/promotion path belongs to D3; do not point clients at an
unreviewed restore or remove isolation merely to make a check pass.

## Version selection, upgrade, and rollback boundaries

Keep the compatible image artifact and backup together. Do not upgrade a
restored baseline automatically. When D3 supplies versioned artifacts, take a
verified backup before its explicit ordered migration, retain the old image,
and start API/worker only after successful migration. A failed migration must
leave the backup and key intact; test recovery into another fresh target before
changing production. A failed `pg_restore` cleanup test is not proof of an
Alembic migration failure or released-image upgrade.

Rollback means restoring a compatible pre-upgrade backup with its matching key,
configuration, and image into a fresh target, then performing a reviewed
cutover. It loses changes made since that snapshot. A blind `alembic downgrade`
cannot undo irreversible schema/data transformations, merged entities, or
external source effects. Ordinary stop/start and image updates must retain the
library volume and original key.

## Repeat the bounded baseline verification

```sh
/your/project/venv/bin/python -m pytest tests/backup_restore -q
python3 scripts/backup_restore/verify_roundtrip.py \
  --image YOUR_ALREADY_BUILT_D1_IMAGE
```

The verification creates two unique projects, no published ports, and dedicated
`source_lucid_d4_test` / `target_lucid_d4_test` databases. It uses synthetic
data and a restricted queue worker, never real sources or providers. It deletes
the original source volume/key/config before restore; checks raw/normalized/
canonical documents, summaries, vector/FTS/RRF retrieval, citations, links,
separate-worker connector decryption, interrupted state, and a real retained
pending job; and exercises wrong/missing keys plus actual `pg_restore` failure
cleanup. Deterministic embedding vectors replace model inference in that
retrieval check. Only the two generated projects/volumes are cleaned up.

See the baseline evidence in the source repository history
for exact results and the remaining D3 acceptance dependency.
