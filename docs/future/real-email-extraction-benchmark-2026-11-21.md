# Extraction comparison on captured email

## Source-provenance correction

The benchmark used `Document.normalized_content`, which the email pipeline saves
**after generative email cleanup**. That cleanup can rewrite or condense the
message and limits its own input to 12,000 characters. The review's original
"Full common source" label was misleading. It has been replaced with an explicit
AI-cleaned-input label and a correction notice.

All 33 benchmark bodies match that stored normalized field; none equals the
separate summary or abstract field. This distinction does not make the input an
original email body. The results below measure extraction from an AI-processed
representation and do not establish performance on original email text or
preservation of facts from the originals. The input selection should have been
checked before the run.

Original body bytes remain stored for all 33 messages, including 28 HTML bodies.
The [completed original-text rerun](original-email-extraction-rerun-2026-11-22.md)
now evaluates separate deterministic body-to-text inputs with no model rewrite.
It also uses original sender subjects: this earlier run supplied `Document.title`,
which differed from the original subject on 32 of 33 messages. NuExtract matched
all 21 reference-present values in the rerun, including one documented recovery
from a memory-guard interruption. LFM was excluded. Frozen predictions, inputs
and this earlier evidence archive remain preserved; the private correction
receipt records the display change separately. The two runs measure different
representations and must not be pooled.

## Completed run on the stored AI-cleaned representation

November 21, 2026, Pacific time. The user explicitly approved sending the fixed
33-message payload to Claude Opus 5.5 through OpenRouter/Amazon Bedrock within a
$3 total cap. NuExtract and LFM then ran locally on identical reference-selected
field questions. No extraction results or associations were written into
Hermione.

**NuExtract matched all 15 order references identified by Opus. LFM matched none
exactly with the frozen prompt.** Missing and ambiguous fields remained difficult:
NuExtract returned a value on all three cases Opus considered ambiguous, and on
one case Opus considered missing. Another missing-field case exhausted its output
allowance. These are disagreements with a provisional model reference, not
human-adjudicated errors.

## Cohort and input

The cohort contains every ready email document in the initial snapshot: 33 unique
stored bodies from 11 sender domains. There was no selection by difficulty,
model output or presence of an identifier. This is a sample of mail Hermione
had already admitted and processed, not a random sample of the whole mailbox.
Reliable thread metadata was unavailable, so distinct body hashes do not establish
independent threads, orders or events.

Each model received the same complete stored AI-cleaned normalized body, subject, sender
domain and date. One email address was masked consistently. No attachments,
recipient metadata, credentials or additional source identifiers were sent.
Nothing was truncated. Body lengths ranged from 61 to 1,620 characters, with a
median of 250. This tests downstream extraction from Hermione's normalized
representation, not the fidelity of original MIME parsing or email cleanup.

Opus considered 24 messages applicable to the merchant order-reference field:
15 present, six not found and three ambiguous. Nine messages were inapplicable.
No message was applicable to the booking-reference or shipped-release-version
fields. The results therefore provide **no real-mail travel or engineering
estimate**. Those classes remain covered only by the separate synthetic tests.

## Paired results

The class definitions and short local prompts came unchanged from the prior
single-field experiment. NuExtract used its native template; LFM used the
generation endpoint and JSON Schema. Both had 4,096 context, a 128-token output
cap, temperature zero, seed 17 and two CPU threads. Opus supplied applicability
before local extraction. Local classification and end-to-end routing were not
evaluated.

| Measure | NuExtract3 Q4_K_M | LFM2.5-350M Q4_0 |
|---|---:|---:|
| Reference-selected field requests | 24 | 24 |
| Complete, valid field outputs | 23 | 24 |
| Exact matches on 15 reference-present values | 15 | 0 |
| JSON-null matches on nine missing/ambiguous fields | 4 | 0 |
| Other values on reference-null fields | 4 | 9 |
| Incomplete outputs on reference-null fields | 1 | 0 |
| Exact agreement across all 24 eligible questions | 19/24 | 0/24 |
| Exact agreement among complete, valid pairs | 19/23 | 0/24 |
| Non-null outputs found literally in the input | 19/19 | 4/24 |

NuExtract agreed on four of the six not-found cases, selected a value in one,
and reached the output cap in one. It selected a value in all three ambiguous
cases. Its incomplete response had 128 generated tokens and `done_reason: length`;
it was not converted to a null answer or silently retried.

LFM returned strings on all 24 questions. Eleven were unknown-like placeholder
strings, nine other strings were absent from the source, and four occurred
literally. On none of the 15 positive cases did its output contain the complete
reference value as a substring. These findings concern this frozen prompt and
configuration, not every possible prompt or fine-tuned version of the model.

The natural sample supports carrying NuExtract forward as a supervised candidate
extractor. It also shows that the abstention/ambiguity problem is present in
ordinary captured mail. LFM's poor result in this configuration is not explained
solely by the earlier synthetic stress cases. Do not combine these agreement
rates with the synthetic accuracy scores: the populations, supplied headers and
reference-labeling methods differ.

## Reference, review and cost

The reference was `anthropic/claude-opus-5.5`, served by Amazon Bedrock through
OpenRouter. Requests fixed that provider, disabled fallback, requested
zero-retention routing and denied data collection. All 33 real-email responses
matched the expected route and passed strict local validation, including literal
source evidence. A strict-schema synthetic probe failed capability routing;
the final prompt-defined JSON payload passed its synthetic probe before use.
No privacy restriction was relaxed to make routing work.

A reference answer with a literal quote is still not ground truth. The private
read-only review includes every local disagreement or incomplete case, available
reference evidence and the common input, plus seeded routing checks from the
inapplicable group. All findings remain unreviewed. There is no confirmation
action, graph write or model-derived factual promotion.

The 33 reference calls reported $0.322440. Including successful synthetic
preflight, known recorded charges were **$0.330412**. Three unsuccessful routing
probes retain $0.033000 of conservative unknown-charge reserves, making total
budget accounting $0.363412 against the $3 cap. There were 38 cloud attempts
including preflight, and 48 local field requests. No additional cohort was
uploaded and there were no automatic retries.

## Runtime and sync

Normal email sync completed before local benchmarking. The backend's resident
generation and embedding models were allowed to expire naturally; NuExtract
and LFM ran serially and also expired naturally. Both local stages observed
normal memory pressure and zero measured swap growth.

| Local observation | NuExtract | LFM |
|---|---:|---:|
| Maximum Ollama-reported model allocation | 2.92 GiB | 267.5 MiB |
| Median observed request time | 1.14 s | 0.21 s |

The request times include the benchmark client's process and monitoring overhead.
Ollama's model/device allocation figures overlap on unified memory and are not
independent physical-RSS measurements. These runs do not establish concurrent
ingest/chat capacity.

The separate [read-only IMAP fix](../history/email-read-only-sync-2026-11-21.md)
was installed before re-enabling the existing source. Capture settings, cursor,
credentials and database were preserved. The corpus grew from 33 to 61 ready
emails, the catch-up poll completed, and the source remains enabled on its
existing one-hour interval with zero consecutive failures. Those newer messages
were **not** added to the approved benchmark cohort.

## Evidence and next gate

Twelve offline harness checks passed. The private packet preserves the approved
scope, exact inputs and preprocessing, code/protocol freeze, routing receipts,
cost ledger, raw predictions, aggregate counts, diagnostics and postflight.
The private files are owner-only and outside Git; no email text or real extracted
values appear in this report.

- [Private side-by-side review](/private/tmp/hermione-real-mail-eval-jxm9r39m/run/review.html)
- [Private aggregate results](/private/tmp/hermione-real-mail-eval-jxm9r39m/run/aggregate.json)
- [Private evidence archive](/private/tmp/hermione-real-mail-eval-jxm9r39m/evidence.private.tar.gz)
- [Matched synthetic single-field comparison](nuextract-single-field-comparison-2026-11-21.md)

The next gate is source adjudication of disagreements and the routing checks,
followed by a larger prospective natural cohort if authorized. Continue reporting
ordinary workload results separately from stress tests. Review field presence,
event ownership and multiple-event handling before selecting a pilot extractor;
all proposed associations still require explicit user confirmation.
