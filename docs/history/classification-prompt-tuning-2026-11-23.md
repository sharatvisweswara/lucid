# Classification prompt tuning — 2026-11-23

The utility from `codex/prompt-improvement` was integrated into main and exercised
against the app's D3 4B classifier. It can generate and evaluate revised class
instructions. The useful product change is a clarified Finance boundary:
**money, payments, billing and financial-account activity**, rather than commerce
generally. Order/shipping/delivery status alone is not Finance.

The adopted wording is:

> Contains financial information about money, payments, billing or financial-account activity.

Finance revision advances to 2. Travel, order and reservation definitions, D3,
the 8K context and the independent 0.5 cutoffs remain unchanged. Source handlers
and the generic pipeline do not acquire Finance-specific branches.

## Utility and evaluation setup

The integrated utility is commit `f0fce0d`, merged by `c6d5817`. Its generic
`optimize`/`Observation` interface was used with a recorded native-runtime adapter
and an OpenRouter reflection callable. The ordinary command-line utility still
uses whole-label-set exact match; the confidence-fitting experiment below uses
a custom evaluator, not a changed CLI default.

- Classifier: cached `hermione-d3-8k`, digest
  `3bda269d53f51cf72f3c899067ad18d6e89544ae4118d230b5cd36b4d656a8e8`,
  context 8192, four independent native scores with inclusive 0.5 cutoffs.
- Reference and reflection: `anthropic/claude-opus-5.5` through OpenRouter,
  pinned to Amazon Bedrock, zero-data-retention/data-collection restrictions and
  no provider fallback. Model weights were not trained or downloaded.
- Runtime: DSPy 3.1.3 and GEPA 0.0.26 in a uv overlay; application dependencies
  and lockfile did not change.
- Input: retained original source envelopes with the production URL-free view,
  never generated summaries. Four sampled/oversized sources from the preceding
  entity experiment were excluded, leaving 28 complete originals.
- Sender domains and entire feed groups stay within one split. Fourteen short
  synthetic examples from the utility supplement the real material. Their
  existing train/validation/test assignments remain fixed.

Reference labels are Opus judgments under the specified class policy, not an
independent human-annotated gold set. The final corpus has 28 originals plus 14
synthetics: **25 train, six validation and 11 fixed test cases**. Validation has
two originals/four synthetics; testing has two original emails, five original
articles and four synthetics. Real positive order/reservation test cases are
absent; the mixed order/travel and reservation positives are synthetic. This
limits conclusions about those classes.

Test inputs were excluded from GEPA's search. Later rounds reuse the earlier
test cases as a fixed regression suite; they are not newly unseen test data.
All raw requests, native probabilities, reference decisions and candidate
instructions are retained privately for further analysis without rerunning them.

## First search: the broad Finance definition

With the original “financial, commercial or payment information” definition,
one source was reference-ambiguous and excluded. The first search therefore used
41 cases: 24 train, six validation and 11 test. Budget 80 finished with 81 metric
evaluations because GEPA checks its budget between batches. Nine distinct prompt
sets were observed, including the seed; eight reflection responses completed.

The best qualifying alternative changed Finance only. It explicitly included
purchase/shipping/delivery updates even without an amount. It was frozen from
training/validation evidence before its test comparison:

| Whole-label exact match under the initial reference policy | Original | Finance alternative |
|---|---:|---:|
| Training, completed paired analysis | 19/24 | 21/24 |
| Validation | 6/6 | 6/6 |
| Fixed test | 11/11 | 11/11 |

The net training improvement combined four recovered Finance labels with two
additional Finance labels that the reference did not expect. A separate existing
false reservation label was unchanged. GEPA's strict-improvement/tie-retains-seed
rule kept the original production wording. The exploratory alternative was tested
once without changing that default selection.

This exposed the actual policy question. The user confirmed **only money,
billing and financial-account activity**. Finance was then relabeled for the 28
originals with that explicit policy; other class labels and splits were preserved.
Four previously positive purchase-only Finance references became negative. The
previously ambiguous source became classifiable, restoring all 42 cases. Those
four earlier apparent model misses were correct negatives under the clarified
policy. The broad commercial rewrite was not adopted.

## Money-only searches

The first money-only wording was a longer explicit list of inclusions/exclusions.
Finance's binary correctness already reached 6/6 on validation, so an exact-match
objective generated no further changes. It missed Finance on the fixed mixed
order/travel example despite an explicit monetary amount: **10/11** test documents
had the full correct label set. That wording was discarded.

Next, a concise policy seed was evaluated with only the Finance component open to
optimization. The objective was `1 - (native_score - binary_reference)^2`; all
other class definitions and scores were reused. This provides ranking information
when cutoff decisions are already correct. It is a fitting objective, not a
claim that the native scores are calibrated probabilities.

Budget 36 ended at 42 metric evaluations at a batch boundary. Four Finance
instructions, including the seed, were evaluated; three reflection proposals
completed. The best generated definition was 1,581 characters, versus the
93-character concise seed.

| Completed checks | Concise policy seed | Generated rewrite |
|---|---:|---:|
| Validation Finance decisions | 6/6 | 6/6 |
| Validation mean squared score error | 0.00039664 | 0.00000759 |
| Fixed-test Finance decisions | 11/11 | 11/11 |
| Fixed-test full label sets | 11/11 | 11/11 |

Both pass the mixed order/travel case and all seven original test documents.
The generated rewrite improves confidence fitting, without improving observed
cutoff decisions. **The concise policy seed is adopted**: it expresses the user's
scope and passes these checks with substantially less instruction text. The
generated rewrite remains an unadopted artifact for comparison. No improvement
in real-world classification accuracy is claimed.

Selected rewrites are evaluated by GEPA on training minibatches, not exhaustively
on every training row. A later optional all-variant/all-row comparison was stopped
by a resource guard. Offline cache inspection records complete validation/test
coverage, six observed training cases for the concise seed, and three for the
final generated rewrite. Missing observations are recorded rather than inferred.
No 42/42 accuracy claim is made for either new prompt. The earlier broad-policy
alternative's paired training table above was completed separately.

## Resource management, corrections and retained evidence

Native calls used production model admission through a disposable API-container
process; no document-understanding runs or graph writes were created. Captured
responses are keyed by exact input, instruction, checkpoint and context. Offline
replay forbids uncaptured network requests.

An experiment-only instruction limit initially rejected a 1,807-character
proposal at 1,800 characters. The limit was corrected before test comparison,
with prior outputs preserved and reused. Interrupting that attempt left one
hosted request with unknown billing status. Its request was retained, its maximum
charge reserved, and one controlled replacement was made within the existing cap.

Swap-growth guards stopped later work. With normal pressure and idle-model
preflight confirmed, runs resumed from cached responses. A task-owned exact-manifest
D3 alias with 30-second residency reduced repeated cold loads; weights, native
model parameters and 8K context were identical. It did not change application
configuration. The alias naturally expired and was removed; the source alias was
verified unchanged. No shared models were forcibly unloaded.

Across the recorded phases, 336 native responses were retained. Input tokens
peaked at 3,324. There were 1,086 normal-pressure and 154 warning-pressure samples,
with no critical samples. Swap peaked at 12,011.5 MiB versus 10,567.75 MiB at the
first recorded phase. Other applications were uncontrolled, so exclusive memory
attribution is not established. No CPU/GPU utilization percentage was measured.
The optional exhaustive comparison stopped at its guard; no more model work was
performed to fill those missing observations.

Known hosted charges total **$0.68764**, plus at most **$0.085296** conservatively
reserved for the interrupted request. Raw private content and credentials are
not committed. The private experiment folder contains original inputs, reference
responses, candidates, all recorded native requests/responses, resource traces,
failed attempts, the adoption decision and offline coverage checks.

Verification: seven prompt-tuning tests pass, including scripted GEPA search,
reflection failure handling and test-split isolation. The adopted Finance policy
passes 61 understanding/entity integration tests against the isolated test DB;
Ruff passes. No migration, class cutoff change, new input-mode logic or library
backfill is required for this definition change.

## Installed outcome

The adopted definition and report are committed as `82fa5b5` on main. The API and
worker were updated using a local source layer over the installed,
dependency-identical linux/arm64 image. Backend image:
`sha256:d825fda702bb8cd390ded1b1c2ffb4ed6131502378ac3e24f39fed5ca898561e`.

Both running processes match the repository's 105-file Python source hash
`8f3954e1ece15e645f3b3d32cbb7628d2f682aecad3a68facc433a8eb5ce8606`.
They report Finance revision 2, the adopted 93-character definition,
`hermione-d3-8k`, context 8192, understanding enabled, and all four cutoffs still
0.5. The other three definitions are unchanged. Liveness, readiness and bootstrap
return HTTP 200. Schema remains at `d0f3a6b9c2e5`; the startup migration check was
idempotent. No inference was invoked by installation checks.

The frontend and desktop app were not replaced or restarted for this backend-only
change. No library backfill was started. Existing analysis becomes policy-stale
and can be retried individually; the deferred backfill remains separate.

Private evidence is retained at
`~/Library/Application Support/Hermione/Experiments/prompt-tuning-2026-11-23`.
Archive verification covers 538 files; compressed size 1,073,134 bytes; SHA-256
`ea9d5dfab52a911431de93769a97a1588e3719c3323438645a9d4403af1cc442`.
Private installation settings and receipt remain beside the walkthrough bundle.
