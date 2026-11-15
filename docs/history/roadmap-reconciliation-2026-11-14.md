# Roadmap reconciliation 2026-11-14

## Branch integration

The audit started on `main` at `42dcfb8`, with `origin/main` at the same commit
after fetching origin. All existing feature branches were already ancestors of
main except the synthesized-report planning work:

| Branch | Integration status |
|---|---|
| `review/sha-21-synthesized-report-plan` | `46df3c4` merged in this reconciliation |
| `sharatvisweswara/plan-synthesized-report` | Same `46df3c4` tip; included by the same merge |
| `sharatvisweswara/sha-55-slack-validation` | Already included in `42dcfb8` |
| `codex/implement-e2e-integration-test-plan` | Already included in `42dcfb8` |

No application-code changes came from the remaining branch. Its report design
is retained with the existing corpus/model prerequisite deferral. Integrating
the design does not enable report implementation or database migrations.

## Corrected feature status

Entity merge/alias was complete but still appeared open in one roadmap section.
Reader controls, snooze, onboarding recovery, Slack summary streams, and durable
chat execution were implemented after the previous roadmap audit. Their entries
now distinguish existing behavior from outstanding acceptance checks.

Plans stay in `docs/plans/` while their verification requirements remain open.
Snooze still needs explicit DST gap/ambiguity behavior and browser coverage of
the reminder loop. Reader/onboarding have manual acceptance work. Slack still
needs real-workspace and lower-noise triage/capacity release checks. Older chat
follow-ups now point to the implemented durable-job history.

Deployment/API guides now describe the shared encrypted-secret store and the
dedicated email/GitHub/Jira/Slack setup routes. The stock Compose environment
still does not provision/pass the encryption key or Slack OAuth configuration.
The generic stream endpoint remains RSS-only; that restriction is distinct
from the dedicated connector endpoints.

## Verification

| Check | Result |
|---|---|
| `task lint` | Passed |
| `npm test` in `web/` | 191 tests passed across 42 files |
| Focused backend pytest run | 80 tests passed |
| `uv run --project .. npm run build` in `web/` | Passed; existing bundle-size warning |
| `uv run task e2e` | Failed: all 5 browser workflows stalled behind saved-origin connection state |

The focused backend command used the dedicated `hermione_test` database and
covered `test_api.py`, `test_docs_service.py`, `test_stream_workers.py`,
`test_slack_adapter.py`, `test_secrets.py`, and `test_chat_turns.py`.

The first plain `npm run build` used system Python and failed because Pillow
was absent. Running through the project's uv environment resolved the tool
dependency without modifying application code or installing global packages.

The browser failures consistently displayed “Checking backend…” with the
connection button disabled after saved-endpoint navigation/reload. API
bootstrap requests succeeded and worker jobs continued. The focused runtime
tests do not catch this browser lifecycle defect. Inspect the startup effect's
guard/cancellation behavior under React StrictMode as a starting hypothesis,
then prove the repair with a focused regression and the real-stack suite.

Local failure evidence is in `.e2e-artifacts/e2e/logs/playwright.log` and the
generated `web/test-results/*/error-context.md` files. These generated artifacts
are not part of the documentation commit. Historical browser passes remain
historical evidence; they do not establish a green baseline for this checkout.
