# Server configuration verification 2026-11-14

## Outcome

D1 is implemented in `fa5f714` and integrated by `4540983`. Docker Compose now
loads the same private operator configuration into migration, API, and worker
services. The settings inventory uses current model/provider names. Explicit
setup preserves a valid key, rejects conflicts without disclosure, and writes
host-owned mode 0600 configuration atomically. Runtime startup validates
structure; model availability checks are bounded and opt-in.

The fresh-install path can build images and start Postgres before an operator
file exists. No key is generated on ordinary backend startup. Connector
credentials remain encrypted in Postgres and available to separate API/worker
processes.

## Verification

- 209 focused API/worker/connector/model/config/secret regressions passed in
  the isolated worker checkout with branch-source imports.
- Fresh disposable Compose verification passed migrations, credential creation
  through API, separate worker decryption/local-fixture authentication, repeated
  setup, restart persistence, and wrong-valid/malformed-key handling.
- Explicit model diagnostics passed missing/unreachable fixtures without
  generation, download, or provider fallback.
- Absent-file setup, exported-key preservation, conflicting-key rejection,
  invoking-host ownership, private mode, and unchanged repeated setup passed.
- Lint, formatting, shell syntax, and diff checks passed.
- Combined main verification: `TEST_DATABASE_URL=.../hermione_merge_test uv run
  pytest -q` passed 516 tests, with 2 skipped. The explicit
  `E2E_DATABASE_URL=.../hermione_e2e uv run task e2e` run passed all five existing
  browser workflows after integrating D0 and D1.

The first combined E2E attempt tried to start another default Compose Postgres
on port 19432, already used by the D0 test server. Reusing that existing server
with the reserved E2E database resolved the infrastructure conflict; no harness
safety guard or production data was changed.

## Scope of evidence

The tested backend image is `hermione-d1-build-2e4b886d-api`, ID
`sha256:c278098fb72bfd80859bb5636aa71d7cb3d15c47c6469dcb11dd0cb8c8aa5017`,
on linux/arm64 with Docker Compose 2.35.1. Tests used local fixtures and dedicated
databases/projects. The deployment verifier removed only its own resources.

This closes configuration and secret provisioning. It does not establish amd64
support, published release artifacts, authenticated remote access, comprehensive
worker readiness, backup/restore, or model inference quality. Those remain D2–D5
and the separate decision-model evaluation plan. Detailed worker build and
acceptance logs remain local under `/tmp/hermione-d1-evidence/`.
