# Application identity

Lucid uses the Python distribution/package lucid, five lucid console entrypoints, the Lucid API bootstrap brand and dev.lucid.desktop desktop identifier. Generic HTTP routes, MCP tools and third-party schema/queue names remain stable. Release 0.1.1 changes application identity without changing the API compatibility version.

## Persisted identity migration

Alembic revision d6f9a2c5e8b1 follows c5e8f2a9b3d6. Stop old writers before applying it to a preserved instance. It removes previous Activity triggers/functions before installing Lucid equivalents and updates the scheduler task name in both native queue tables. It preserves IDs, arguments, scheduling timestamps, locks, corpus bytes and ciphertext. A conflicting periodic identity fails transactionally for operator review instead of discarding state. Repeated migration/native SQL installation is idempotent. Downgrade restores prior task/object identities; it is not a general data rollback policy.

The unnamed scheduler task uses its full dotted Python path as persisted identity, while explicitly named tasks keep their existing names. Advisory locks and newly derived association-policy UUID namespaces use lucid: old and new writers must never run concurrently against one library. Existing opaque IDs are retained.

## Deliberate previous-name references

The exact transition path/line inventory is saved under local/project-transition/implementation/remaining-old-references.json. Previous-brand strings are allowed only in:

- The old-identity constants and cleanup code in migrations/versions/d6f9a2c5e8b1_lucid_identity.py and a6c8d0e2f4b6_activity_journal.py, required to migrate or remove installed objects.
- Synthetic old-install, original-source-fidelity and rejection fixtures in tests/test_lucid_identity_migration.py and tests/test_e2e_reset_db.py.
- Frozen scripts/*/evidence/* outputs, non-Markdown docs/history records and documentation history inline/fenced evidence: actual prior paths/image names, captured commands, immutable migration IDs and commit-pinned source trees. Superseded design records in docs/history also retain their original proposed symbols and command examples; these describe the historical design, not current runnable guidance.
- docs/plans/lucid-rename.md, the original transition inventory and authorization record, retained until full live rollout.
- Private-directory exclusions in .gitignore/.dockerignore and the source-distribution configuration intentionally protecting either old or new instance data.

All active imports, entrypoints, product checks, environment keys, registry/repository guards and operational defaults use Lucid. Immutable git history, vendor identifiers and original source documents are not rewritten. Deprecated finance-app provenance is labeled Lucid Archive to distinguish it from this knowledge engine.

## Development and fixture boundaries

Source Compose binds database, API and web to 127.0.0.1 by default. LUCID_DB_PORT, LUCID_API_PORT and LUCID_WEB_PORT select host ports; LUCID_BIND_ADDRESS is an explicit address override. Pytest accepts only lucid_test; the e2e reset helper accepts only lucid_e2e. The synthetic e2e API/worker wrapper refuses any other database and substitutes IMAP network I/O only in its fixture process.

This source phase does not change an installed personal instance, rename GitHub, publish packages, rotate credentials, install a license or move the active checkout. Approved canonical Lucid icons are generated from the editable vector master; the logo implementation and source integration reports under local/project-transition record their verification separately from installed-app acceptance.
