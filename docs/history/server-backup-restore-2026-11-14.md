# Independent D4 backup/restore baseline evidence — 2026-11-14

Outcome: the bounded D1-based backup/restore utility baseline passed. This is
not completion of D4's released-image upgrade/migration acceptance. No D3
release artifacts were built, published, upgraded, or accepted in this work.

## Baseline and scope

- Starting revision: `6a958cb9fa1f044d2b86886a4a1804d9b495640a` (verified D1).
- Branch: `sharatvisweswara/hermione-d4-backup-baseline`.
- Existing local backend tag: `hermione-d1-build-2e4b886d-api`.
- Backend image: `sha256:c278098fb72bfd80859bb5636aa71d7cb3d15c47c6469dcb11dd0cb8c8aa5017`;
  linux/arm64, app version `0.1.0`.
- Postgres image: `pgvector/pgvector:pg17`,
  `sha256:ea96e1a928194d1e68177f53a4d05cf972ce6bbf2eeff6d7e94b447b95c6395c`, arm64.
- Postgres server: `17.12 (Debian 17.12-1.pgdg12+1)`.
- Restored Alembic revision: `e8f2b3c4d5e6`.
- Docker Compose: `2.35.1`.

Changes are confined to `scripts/backup_restore/`, focused tests under
`tests/backup_restore/`, the [operator guide](../guides/backup-restore.md),
and this report. Compose/env/setup/config/CLI, health/heartbeat, frontend,
model evaluation, roadmap, and plan files were not edited. The existing image
was reused with no rebuild or pull. No subagents or helper workers were used.

## Commands and exact results

```text
/Users/sharat/Projects/hermione/.venv/bin/python -m pytest tests/backup_restore -q
..........................................                               [100%]
42 passed in 1.65s

/Users/sharat/Projects/hermione/.venv/bin/ruff check scripts/backup_restore tests/backup_restore
All checks passed!

/Users/sharat/Projects/hermione/.venv/bin/ruff format --check scripts/backup_restore tests/backup_restore
4 files already formatted

python3 scripts/backup_restore/verify_roundtrip.py --image hermione-d1-build-2e4b886d-api
exit 0
```

The final disposable verification reported:

```text
Seeded corpus, citations, encrypted disabled connector, pending and interrupted work.
PASS backup source key mismatch rejected, private staging removed, original API/worker resumed.
Backup complete; private archive created (contains secrets).
PASS source API/worker resumed after backup.
PASS missing/wrong keys rejected before target creation even with recomputed checksums.
PASS actual pg_restore command failure removed only its fresh target directory/project/volume; original backup retained.
Restore complete in isolated project; API/worker remain stopped. Review before resume.
PASS restored: 2 ready documents/raw/normalized/canonical, 2 summaries/chunks/vectors, 1 relationship, saved citations, hybrid retrieval and 2 resolved citations; separate target worker decrypted connector; interrupted jobs/doc/chat/ask failed; pending job retained; partial chat draft retained.
PASS separate restricted Procrastinate worker consumed pending job exactly once; interrupted job was not replayed.
PASS all disposable D4 resources removed; D3 release/upgrade acceptance remains open.
```

Final projects were `hermione-d4-source-2ff6725d89` and
`hermione-d4-target-2ff6725d89`; databases were
`source_hermione_d4_test` and `target_hermione_d4_test`. Neither project published
ports. The synthetic archive SHA-256 was
`fd93522781fa76f25ef6c1b74197468e728649b4124e597611e3cd5839a5bc8b`.
The private archive and all fixture secrets/configuration were deleted with
the disposable temporary directory; they are not committed as evidence.

Three development roundtrips passed, with the final full run exercising the final topology and recovery
behavior. The final focused checks also verified key/checksum binding under both
normal and optimized Python interpreters, with unknown env hooks excluded and
no diagnostic output on failure. Earlier successful runs were repeated after adding effective
source-container configuration checks, unlabeled target-name collision checks,
parsed Settings-only restore environment injection, and actual restore-command
failure cleanup. Binding validation uses explicit exceptions so Python optimization
cannot remove security checks. The final focused suite supersedes the earlier 24-, 29-, and
30- and 40-test intermediate runs.

## What the real roundtrip establishes

The source API ran in one container. The source worker ran independently,
listening only to an empty fixture queue; no source/provider queue was consumed.
Synthetic ORM fixtures created two ready documents containing original bytes,
normalized markdown, canonical JSON, summaries, structural chunks with stored
vectors, one document relationship, and saved chat citations. A disabled GitHub
connector referenced encrypted synthetic token material. Additional rows
represented an interrupted document, ask session, running chat with a persisted
partial draft, a `doing` queue job, and a pending probe job.

The backup stopped the actual source services, used a Postgres consistent
custom-format dump, verified the private file against both containers'
effective Settings and connector ciphertext, and resumed the original services.
A source key mismatch deliberately failed the same path: no archive was
published, staging disappeared, and both original services resumed.

Before restore, the source project's containers/network/volume and its operator
env/key/config were removed. Restore therefore had no original database or
source configuration path to use. It used only the archive and explicitly
selected local images. A new project with internal-only networking, a fresh
Postgres volume/password, and no published ports was generated. The archived
Compose configuration was never executed. API/worker remained stopped.
Archive/restored files were asserted mode 0600, the restored directory mode
0700, and restored files owned by the invoking operator.

A separate one-off target worker service decrypted the connector through the
normal secret resolver. It verified exact raw/normalized/canonical content,
summary/chunk/link counts, stored vectors, saved citations, and live Postgres
vector/full-text/RRF retrieval plus citation resolution. Embedding generation
was replaced with a deterministic three-dimensional vector in the fixture;
there was no model inference or provider request. This establishes restored
retrieval state, not model quality or a production model deployment.

Transactional restore reconciliation marked interrupted jobs/documents/ask
sessions/chat failed, removed stale queue-worker registrations, retained the
partial chat draft, and appended a sequenced chat failure event. The pending
probe remained `todo`. A second separate restricted Procrastinate worker then
consumed that pending job once, committed its durable result, and left the
interrupted job failed. Interrupted states were deliberately seeded; no real
external effect was executed or replayed. Other pending source jobs are kept
for explicit operator review before a serving worker resumes.

Wrong and missing archived keys were rejected before target creation even
after recomputing the affected payload checksum. A separately constructed
archive with a correctly bound but invalid custom dump reached a real
`pg_restore` failure; the new target directory/project/volume were removed,
while the original valid backup remained usable for the subsequent successful
restore.

The focused tests additionally cover each missing/corrupted archive component,
unsupported manifest, ownership mismatch, unsafe permissions, duplicate or
unexpected members, traversal/absolute paths, symlinks/hard links/directories,
atomic no-overwrite publication, existing target directories, existing labeled
resources and unlabeled name collisions, explicit isolation, literal Compose
value escaping, preallocation key failure, source stop/SQL failure recovery,
restore failure cleanup, and cleanup failure retaining the private target for
manual repair. Subprocess error tests assert secret output is suppressed.

Final Docker inspection showed no `hermione-d4-*` volume or running container.
The pre-existing `hermione-d0-connection-postgres-1` on port 19432 and BuildKit
container remained present. No other project's volumes or containers were
removed.

## Remaining release and operational acceptance

D3 must still provide versioned backend/web artifacts, the supported private
client-access path, and the compatible image distribution/promotion contract.
D4 still needs a genuine released-version upgrade and simulated Alembic
migration failure with verified recoverability against those artifacts. The
actual failed `pg_restore` check above is a utility failure-cleanup check, not
that migration-failure acceptance. Only arm64 local images were exercised.

The baseline intentionally restores only the exact backed-up app/Postgres image
IDs and does not run migrations. A rollback restores a compatible pre-upgrade
backup/key/config/image into a fresh target; it does not blindly downgrade
schema or undo external source effects. Promotion, real model inference,
client access after cutover, and real source reconnection were not exercised.

## Source-review follow-up — bounded copying and group preflight

Restore now copies every validated archive member into its fresh private target
with an explicit 1 MiB streaming buffer and exclusive mode-0600 file creation.
The regression drives the restore path with a multi-megabyte dump, wraps dump
readers to reject unbounded or oversized reads, and checks the digest received
by the simulated `pg_restore` command. It also checks that multiple bounded
staging reads occurred and restored files remain private. This catches the
previous `read_bytes()` transfer rather than only testing a copy helper.

Backup now rejects an operator env file whose group differs from the invoking
primary GID before inspecting images, contacting Compose, or stopping services.
The error explains changing the file group with `chgrp` or running with that
group as the primary GID. A regression verifies the early rejection and that
the private source file is unchanged.

Follow-up validation: focused pytest **44 passed in 1.18s**, Ruff lint
**all checks passed**, Ruff format **4 files already formatted**, and
`git diff --check` passed. The earlier Docker roundtrip was not repeated:
these changes affect host-side payload copying and preflight only; the
focused regression exercises the changed restore transfer and keeps image,
Postgres, queue, and reconciliation behavior unchanged. D3 release/upgrade
acceptance remains open.

## D3 CORS JSON follow-up — inert complex Settings parsing

D3's explicit operator-file `CORS_ORIGINS` exposed a helper regression: passing
a JSON string directly as a `Settings` constructor argument does not apply the
native environment source's JSON decoding. The same problem affected actual
Docker `Config.Env` strings. Before the fix, both valid quoted and unquoted
CORS-array regressions failed with helper exit 42 (**2 failed, 59 deselected**).

The helper now uses one shared parser for operator and runtime inputs. It
filters to known Settings fields, uses Pydantic Settings' complex-value JSON
decoder only for complex fields, then applies the real application Settings
validation. Scalar secrets remain literal. Malformed JSON, objects/scalars/null,
invalid list elements, and empty complex strings fail with no stdout/stderr;
there is no fallback to defaults. Valid but different runtime CORS also fails
the effective-settings comparison. Unknown hooks and unrelated secret keys do
not enter the generated environment or helper result.

Final focused validation:

```text
/Users/sharat/Projects/hermione/.venv/bin/python -m pytest tests/backup_restore -q
.............................................................            [100%]
61 passed in 4.89s

/Users/sharat/Projects/hermione/.venv/bin/ruff check scripts/backup_restore tests/backup_restore
All checks passed!
```

The valid-input tests compare the complete native app Settings loaded from the
source env against the complete Settings loaded from the emitted restore env,
including explicit JSON CORS, a boolean, and a synthetic scalar API key with
literal dollar/bracket characters. Quoted/unquoted operator JSON and equivalent
runtime JSON whitespace compare correctly. Feeding the emitted environment
back through the helper with its original proof succeeds with identical values,
establishing repeated backup/restore usability. Fourteen malformed/shape cases
cover both operator and runtime input paths with empty diagnostic output.

A bounded network-disabled Docker helper smoke also passed against the existing
`hermione-d3-bundle-smoke-api:latest` image, ID
`sha256:d5fb1db289ad5edc20f6ee1d525fa298c87197dff20d39d1d8b923ff87a1be85`.
It exercised valid source/runtime CORS JSON, full native Settings equality,
repeated restore-environment parsing with the original binding, eight invalid
operator/runtime cases, scalar-secret preservation, and unknown-hook/secret
exclusion. The host injected only the updated helper program and synthetic
private stdin; no image was rebuilt or pulled, no ports/project/database were
created, and no sources/providers were contacted. All temporary synthetic
configuration was removed and no secret values were printed.

The full database roundtrip was not repeated for this parsing-only change.
The D3 worker retains ownership of its explicit CORS JSON and final bundle
backup smoke. D3 release/upgrade acceptance remains open.
