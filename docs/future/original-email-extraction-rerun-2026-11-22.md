# Extraction rerun on original email text

The user requested a rerun on original text, excluding LFM. NuExtract3 matched
**all 21 merchant order references** identified by the Opus reference across the
same 33 messages. It supplied values on two reference-null questions and exhausted
its output allowance on the third. These are unreviewed model-reference
agreements, not human-adjudicated accuracy or permission to create factual links.

## Input provenance

The run used the same ordered 33 documents as the
[earlier AI-cleaned comparison](real-email-extraction-benchmark-2026-11-21.md).
Each retained selected MIME body was converted independently: 28 HTML bodies and
five plain-text bodies, totalling 2,427,677 original bytes. HTML conversion used
deterministic parsing, removed head/script/style/comments, preserved text and
block/table boundaries, and included image alt text. No model rewrote, shortened
or selected the content. Quoted text, footers and preheaders remained. Hidden link
destinations were retained privately as provenance rather than appended to model
input. Visible URLs remained except four sensitive links; seven email addresses
were consistently masked. Plain-text bodies received newline normalization and
the same redaction rules.

Each model received the same converted body and original sender Subject,
From-domain and Date. The earlier benchmark had supplied `Document.title` as
Subject; this differed from the original subject on 32 of 33 messages. Body text
now ranged from 119 to 13,245 characters, median 1,710. These are retained selected
MIME bodies, not full RFC822 messages, attachments or a new mailbox sample.
Conversion of all 33 inputs reproduced byte-for-byte from retained originals.

The cohort is Hermione-admitted ready mail, not a random mailbox sample. Reliable
thread metadata is unavailable. Nine messages were inapplicable to all three
registered fields. All 24 applicable questions concerned merchant order
references; no real booking-reference or shipped-release-version cases occurred.
Local classification and association building were not tested.

## Models and fixed settings

- Local: `numind/nuextract3:Q4_K_M`, digest
  `d688f2bc1405353a3fbf8e48bbbff45a49c79f81a6111adc6d2a09739cebbf91`.
  Native template, 16,384 context, 128 output tokens, temperature zero, seed 17,
  two CPU threads and 20-second residency. Context increased from the earlier
  4,096 setting before inference so every full input fit; no input was truncated.
- Reference: `anthropic/claude-opus-5.5` through OpenRouter/Amazon Bedrock, strict
  client-validated prompt-defined JSON and verbatim supporting quotes. All 33
  responses validated. Provider selection was fixed, fallback disabled, with
  zero-retention and no-training routing preferences requested.
- LFM was excluded from this run.

Opus selected applicable fields before NuExtract ran. It identified 21 present
values, two not-found cases and one ambiguous case. Its reference is provisional;
source review is still needed, particularly for choosing the correct entity.

## Results and resource recovery

| Measure | Primary pass | With one documented resource recovery |
|---|---:|---:|
| Unique applicable questions | 24 | 24 |
| Local attempts | 24 | 25 |
| Complete valid outputs | 22 | 23 |
| Exact matches on 21 reference-present values | 20 | 21 |
| Values supplied on three reference-null cases | 2 | 2 |
| Output-limit incomplete responses | 1 | 1 |
| Resource-interrupted questions without output | 1 | 0 |
| Exact agreement across all eligible questions | 20/24 | 21/24 |

Both reference-null disagreements were literal strings in the input: one where
Opus reported no target reference and one where it reported ambiguity. Literal
copying therefore remains insufficient to establish the right field/entity.
The remaining not-found case exhausted 128 output tokens; it was neither scored
as a null nor retried. All 23 complete non-null outputs occurred literally in the
common input.

The primary pass stopped the last request after sustained macOS memory warning
and swap growth triggered the existing guard. Reported model allocation was
about 3.13 GiB. This establishes a host-pressure interruption, not an OOM or an
attribution of all memory use to NuExtract. The original failure remains intact.
After 60.56 seconds of measured normal pressure, no resident models/runners,
no queued/running backend work and stable swap, that one byte-identical request
was replayed once with unchanged settings and guard. It matched the reference;
the recovery observed normal pressure and no swap growth. No wrong, incomplete or
invalid output was retried. Separate amended results preserve this distinction.
Afterward, the model expired naturally; pressure was normal, no model remained
resident, and backend readiness and the idle queue were verified.

## What changed from the AI-cleaned input

All 15 previously reference-present values stayed identical. The original-text
reference identified six additional present values: four previously not-found
and two previously ambiguous. Four of the 21 new exact value strings were absent
from the earlier common input. This supports retaining original evidence for
extraction. It is not a body-only causal experiment: original subjects, body
representation and local context also changed, and neither reference was human
adjudicated. Do not combine the two runs as one accuracy sample.

The evidence supports NuExtract as a candidate for supervised extraction of
present order references in this small natural cohort. It does not validate
missing-field handling, local classification, other classes, or automatic
associations. The pilot should display evidence and fuzzy associations as
suggestions requiring confirmation, as already planned.

## Cost and reproducible evidence

The 33 new reference calls cost **$0.598660**. Cumulative known charges including
the earlier phase were **$0.929072**, plus **$0.033000** reserved for prior routing
attempts without known charges: **$0.962072 accounted against the $3 ceiling**.
There were 71 cumulative cloud attempts. No newer synced mail was uploaded.

Private files contain email evidence and stay outside Git; no predictions or
associations were written to Hermione core. The review includes every disagreement
or incomplete result, the recovered result, and seeded samples of agreements and
inapplicable messages. Original and amended results are separate.

- [Original-text review, including recovery](/private/tmp/hermione-original-mail-eval-533c3zjs/run/review.amended.html)
- [Primary-pass review](/private/tmp/hermione-original-mail-eval-533c3zjs/run/review.html)
- [Private evidence archive](/private/tmp/hermione-original-mail-eval-533c3zjs/evidence.private.tar.gz)

Input SHA-256:
`fcc16ee5e996adac4d5144d1cef21da59c0e19b821c7f8f4b7635a7e8d9d3fc2`.
Run freeze: `b1d570dd869c9bbd199941c13aac5cd1dfbcdf39c9a87c31d8ce136432948fdf`.
Archive: `630145a454b35b8e7f9806dbca70d9cefb736c47d7decea825bf275f4188abb7`,
908,401 bytes; 187 payload files verified against recorded checksums. Archive
creation checked payloads against configured secret values without emitting
those values. Raw source text and extracted private values are absent from this
repository report.

Verification: eight deterministic conversion tests, eight offline harness tests
and six resource-recovery tests passed. Recorded cloud and primary local outputs
were revalidated against their raw request/response hashes; the recovery request
was byte-identical to the failed request and its response was independently
parsed and scored by the unchanged comparison logic.
