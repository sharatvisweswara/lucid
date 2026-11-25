# Privacy monetary-unit correction — 2026-11-25

A reported card payment summary displayed $2299 instead of $22.99. The original
provider record stored 2299 minor units and the readable body correctly displayed
USD 22.99. However, the structured model input still included integer minor units
and raw authorization/clearing event amounts. The summary model interpreted those
integers as dollars. A second observed transaction had the same scale error.

The fix normalizes model-facing monetary values to exact Decimal strings before
generic analysis. Raw integers remain in immutable provider observations. Unknown
currency/exponent values are not guessed or exposed as ambiguous model money;
event amounts without currency are omitted. Lifecycle events remain events of
one transaction. A normalization revision makes ordinary sync refresh old source
projections even when the provider fingerprint has not changed.

A registered Finance summary validator compares explicit currency amounts with
typed source values, including retained minor-unit/exponent representations. It
rejects changed scales/values and records the rejected output before using a
deterministic source fallback. The shared classification/extraction/summary
orchestrator has no Privacy or finance branch. Untyped fields on other sources
do not activate monetary validation. No model, cutoff, context limit or global
classification prompt was changed.

Validation: 90 focused tests passed before the final untyped-input regressions;
the complete final backend suite passed **1126 tests**, with four opt-in model
tests skipped and one existing warning, in 46.22 seconds. Source/tests Ruff and
whitespace checks passed. Coverage includes positive/refund values, zero/two/
three-decimal currencies, no raw cents in model input, normalization-only refresh,
legacy typed evidence and actual summary-service fallback/audit behavior.

Tests use a task-owned tmpfs Postgres instance and fixture providers/models.
Live inspection was limited to the reported transactions and aggregate work
counts; no credential was read, provider request made or model run started.
Deployment and correction results are recorded below once complete.
