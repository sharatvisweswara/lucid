# Multi-label decision-model comparison

**Status: completed at the user-selected small-model boundary; larger-model testing cancelled.** The user requested local decision models under 1B, then 2B, then 4B, with nothing larger. The user subsequently decided that the completed candidates were sufficient and requested a Tev1 → NuExtract pipeline spike instead. The 4B packages were not downloaded or loaded. This is an isolated experiment; no runtime classifier or Hermione facts were changed.

## What the completed tiers show

**Tev1 0.8B is the strongest small-model starting point under this frozen prompt and the baseline 0.5 cutoff.** It matched 23/24 synthetic label sets, including all eight multi-label cases. On valid native full-email pairs it found 24/25 reference-positive finance cases, with three extra travel and four extra engineering labels; one overlong native input was unavailable. This is a candidate for further analysis, not a universal ranking.

**d1 2B matched all 24 short synthetic label sets**, but found only 16/26 finance-positive real emails at the same cutoff. d1-omni 2B found 25/26, with 19 extra travel labels. Strands 2B and d3 2B also looked substantially stronger on the short controls than the original email corpus. Bigger did not consistently mean better on this task.

**The window aggregation policy is a major part of the result.** It restores coverage for short-context models but max aggregation often adds travel/engineering labels. Laya is the smallest and fastest family here, while its short native context and complete-text aggregation both need care. The current figures justify analyzing class-specific thresholds and aggregation on the retained scores before choosing a router.

Opus is a provisional control, so disagreements still need source review. All control/category outputs and local scores remain available; changing analysis does not require more inference.

## Cohort and independent category contract

Every document was evaluated independently for **finance/commerce**, **travel** and **engineering**. Zero, one or several labels can apply; scores never compete across these categories. Native `noul` returns the probability of true for each question, with the complement belonging only to that same question. The baseline cutoff is 0.5 per class. All raw scores remain available for different per-class cutoffs and later analysis.

The primary cohort is the same **33 original emails** from the [original-text extraction rerun](original-email-extraction-rerun-2026-11-22.md): retained selected MIME bodies, deterministic HTML/plain-text conversion and original sender metadata. No AI-cleaned summary replaced the body, no new email was selected, and no attachment/OCR or complete RFC822 processing is implied. Seven addresses and four sensitive visible links retain the same masks.

Opus independently labeled 26 emails finance and seven not finance; all 33 were negative for travel and engineering. These broad-topic labels differ from the earlier order-reference applicability test. This natural cohort therefore measures finance recall and false positive categories, but cannot measure real-mail travel/engineering recall. It is admitted mail, not a random mailbox sample or independent-thread sample.

A separate **24 ordinary synthetic documents** supply four examples for each individual category, two for each pair, two covering all three and four covering none. There are ten positive memberships per class and eight multi-label documents. They are not edge-case-heavy fixtures, but remain same-author synthetic controls, not representative real-world gold. They are never pooled into the real-email quality numbers.

Finance includes banking, payments, accounts, investments, tax, invoices, purchases, orders, receipts and refunds; incidental prices alone do not suffice. Travel covers passenger transport, accommodation, trips and itineraries, excluding delivery of purchased goods alone. Engineering covers substantive development, releases, APIs, bugs, incidents and technical operations; merely buying/using a technology product does not suffice. Definitions are registry data shared across models, not domain-specific engine branches.

## Opus control

`anthropic/claude-opus-5.5` completed **57/57 valid responses** through OpenRouter/Amazon Bedrock with the previously selected fixed route, provider fallback disabled and zero-retention/no-training preferences requested. It returned an independent yes/no/unknown judgment, supporting literal quotes, brief reason and optional self-reported probability per class. Its probabilities are recorded as self-reports rather than native or validated calibrated scores. Its labels remain provisional model judgments awaiting source review. No category was forced to be the winner.

The new reference calls cost **$0.580976**. This experiment chain now has **$1.510048 known charges + $0.033000 prior unknown-charge reserves = $1.543048 accounted**, below the existing $3 ceiling. There were 57 new calls, 128 cumulative attempts including earlier phases. No more control calls are needed for analysis.

## Read these two inference views separately

1. **Native full input:** every model received the complete common text. Short-context models may reject it or clip its tail. In particular, the [inspected Ollama 0.40.17 Laya scorer](https://github.com/ollama/ollama/blob/v0.40.17/mlxrunner/model/laya/score.go#L79) keeps only the start of an overlong state. A returned probability is not proof that all source text was read. Coverage is recorded per request.
2. **Complete-evidence windows:** documents above a conservative model-specific byte budget also received overlapping deterministic windows covering every source character. The initial document routing score is the maximum native probability per class across all successful windows. If the whole text fits the conservative budget, its full-input score is used. Any missing/failed window makes this view unavailable rather than a negative. **A maximum across windows is not a calibrated document probability.** More windows can amplify false positives; models with different window sizes are not an isolated architecture-only comparison.

All per-window inputs, offsets and native probabilities are retained. Mean, length-weighted, top-k, noisy-OR or other aggregation and cutoffs can be explored offline. The present report does not silently replace a native score with a newly calibrated probability.

## Native full-input results at 0.5

Finance hits count agreement with Opus among reference-positive cases having valid local outputs. Travel/engineering positives are all false relative to Opus in this real-email cohort. Class-pair coverage exposes unavailable native full-input responses. Laya values may reflect clipped text.

| Model | Finance hits / eligible positives | Extra travel labels | Extra engineering labels | Valid real-email class pairs | Synthetic exact label sets / 24 | Synthetic multi-label exact / 8 |
|---|---:|---:|---:|---:|---:|---:|
| laya-multilingual-322m | 18/26 | 17 | 6 | 99/99 | 7/24 | 1/8 |
| laya-english-421m | 20/26 | 4 | 11 | 99/99 | 10/24 | 2/8 |
| laya-typed-421m | 8/26 | 0 | 14 | 99/99 | 16/24 | 4/8 |
| d1-omni-600m | 3/26 | 0 | 3 | 99/99 | 12/24 | 1/8 |
| tev1-0.8b | 24/25 | 3 | 4 | 96/99 | 23/24 | 8/8 |
| kev-0.8b | 25/26 | 24 | 4 | 99/99 | 18/24 | 4/8 |
| strands-2b | 2/25 | 9 | 0 | 96/99 | 22/24 | 6/8 |
| d1-2b | 16/26 | 10 | 0 | 99/99 | 24/24 | 8/8 |
| d1-omni-2b | 25/26 | 19 | 0 | 99/99 | 23/24 | 8/8 |
| d3-2b | 7/25 | 15 | 0 | 96/99 | 23/24 | 7/8 |

## Complete-evidence max-of-window results at 0.5

These measure the combined model + windowing + max-aggregation policy, not isolated full-document model quality. Finance false positives mean the seven reference-negative emails that received a finance label.

| Model | Finance hits / 26 | Finance false positives / 7 | Extra travel / 33 | Extra engineering / 33 | Complete documents / 57 | Synthetic micro F1 against Opus |
|---|---:|---:|---:|---:|---:|---:|
| laya-multilingual-322m | 26/26 | 4 | 27 | 27 | 57 | 0.607 |
| laya-english-421m | 25/26 | 4 | 30 | 23 | 57 | 0.704 |
| laya-typed-421m | 24/26 | 1 | 23 | 25 | 57 | 0.852 |
| d1-omni-600m | 4/26 | 0 | 1 | 3 | 57 | 0.723 |
| tev1-0.8b | 26/26 | 0 | 15 | 12 | 57 | 0.984 |
| kev-0.8b | 25/26 | 0 | 24 | 4 | 57 | 0.881 |
| strands-2b | 3/26 | 0 | 9 | 0 | 57 | 0.966 |
| d1-2b | 16/26 | 0 | 10 | 0 | 57 | 1.000 |
| d1-omni-2b | 25/26 | 0 | 19 | 0 | 57 | 0.984 |
| d3-2b | 8/26 | 0 | 16 | 0 | 57 | 0.983 |

## Resource and latency evidence

Host: Apple M4 Pro, 24 GiB unified memory; Ollama server 0.40.17. Models ran sequentially. Times are end-to-end client measurements including HTTP, process startup and monitoring, not isolated kernel timings. Reported allocation peaks also reflect different request/window counts and allocator/cache history; they are not steady-state weight-memory requirements. The full-input median mixes documents of different lengths. The complete-evidence median sums required window request times per document; it excludes model-recycling quiet waits. Compilation/filesystem caches were not controlled, so cold observations are process-load observations, not guaranteed cold-disk benchmarks.

| Model | Full-input median seconds | Complete-evidence median seconds/document | First request seconds | Peak reported model allocation GiB | Observed context | Resource interruptions | Proactive recycles |
|---|---:|---:|---:|---:|---|---:|---:|
| laya-multilingual-322m | 0.127 | 0.219 | 2.084 | 1.10 | 1024 | 0 | 0 |
| laya-english-421m | 0.214 | 0.538 | 0.603 | 1.28 | 512 | 0 | 0 |
| laya-typed-421m | 0.237 | 0.372 | 0.827 | 1.28 | 1024 | 0 | 0 |
| d1-omni-600m | 0.303 | 0.303 | 2.506 | 2.59 | 16384 | 0 | 0 |
| tev1-0.8b | 0.263 | 0.614 | 1.680 | 8.04 | 2048 | 1 | 0 |
| kev-0.8b | 0.297 | 0.297 | 1.134 | 8.05 | 73728 | 1 | 0 |
| strands-2b | 0.728 | 0.763 | 3.123 | 6.94 | 4096 | 0 | 0 |
| d1-2b | 0.453 | 0.453 | 1.986 | 2.69 | 8192 | 0 | 0 |
| d1-omni-2b | 0.452 | 0.452 | 1.953 | 2.91 | 8192 | 0 | 0 |
| d3-2b | 1.008 | 1.020 | 4.857 | 3.39 | 4096 | 0 | 0 |

Ollama-reported allocation is not process RSS or exclusive physical-memory use. The Tev1 0.8B and Kev 0.8B runs each crossed the 8 GiB allocation guard once while host pressure remained normal; one recorded identical recovery per model completed the interrupted question. Those originals remain in the ledger. This is not evidence of an OOM or proof of a memory leak. The small-tier warning timer was request-local; later resource-only amendments carry it across requests. Critical-pressure and allocation checks were active throughout.

For the subsequent tiers, study-owned aliases set explicit context limits while every non-parameter weight/tokenizer/license layer digest, size, tensor/file name and ordering matches its pinned parent; only Ollama’s source annotation is ignored in the comparison. Model state is recycled before the next request at 7 GiB reported allocation, with a fresh quiet window. This avoids replaying already completed work. The 8 GiB guard and pressure/swap checks remain active. Failed provenance-reader setup attempts were preserved and repaired before 2B inference; no model-quality retries resulted.

The benchmark waited for the normal email-sync models to expire naturally. It did not unload unrelated models, pause normal sync, change the backend provider or rewrite app configuration.

## Model scope and reproducibility

Explicit tags and content digests are in the frozen model inventory. Formats differ; this is an operational comparison of selected packages, not a precision-matched model-family study. Defaults such as `kev` can select 9B and were never used. Models above the requested tier were excluded. The unrequested d1 3B checkpoint and duplicate precision variants were not additional candidates.

- Sub-1B: [Laya multilingual 322M, English 421M and typed-decisions 421M](https://ollama.com/library/laya/tags), [d1-omni 600M Q8_0](https://ollama.com/library/d1-omni/tags), [Tev1 0.8B MXFP8](https://ollama.com/library/tev1/tags), [Kev 0.8B MXFP8](https://ollama.com/library/kev/tags).
- 2B: [Strands MXFP8](https://ollama.com/library/strands-decider), [d1 MXFP8](https://ollama.com/library/d1/tags), [d1-omni MXFP8](https://ollama.com/library/d1-omni/tags), [d3 MXFP8](https://ollama.com/library/d3/tags).
- Cancelled 4B tier: Tev1 MXFP8, Kev Q4_K_M, d3 MXFP8 and [pplx-decider-flash MXFP8](https://ollama.com/library/pplx-decider-flash/tags). Nimble, Nimble-v3, Clef, Clef-Flash, AutoTrust-Jev and full pplx-decider are outside the requested sizes.

Inference was frozen before any predictions. Extra diagnostic outputs retain one warm repeat, reversed question order and independent binary A/B choices on one ordinary synthetic three-category document. Those are sensitivity probes, not separately measured whole-cohort model variants. All raw control and local requests, responses, native usage, coverage, per-attempt timing, resource samples, failures, recoveries, cutoff curves and source provenance stay private outside Git.

The current test cohort can support exploratory analysis and comparison, not an independently validated tuned threshold or calibrated real-world error rate. In particular, zero real travel/engineering positives precludes recall claims for those classes. Associations remain suggestions requiring confirmation; this classification experiment did not create associations.

## Cached extraction routing sensitivity

An additional offline join compares the saved classifier scores with the previous NuExtract experiment on the identical source hashes. All 21 prior reference-present order references had matched NuExtract outputs. At 0.5, native Tev1 0.8B would retain 20/21 and its complete-evidence max view 21/21; d1-omni 2B would retain 21/21 in either view. These are prospective gates on independently saved results, not a new end-to-end extraction run or proof that the prior reference fields are human-verified facts. Per-model/per-cutoff kept, excluded and unavailable counts remain private for analysis.

## Verification

Fourteen offline contract/resource/metric tests passed. The offline audit revalidated all nine original frozen file hashes, all 57 control request/response pairs, every recorded local request/response hash and parsed probability, source-window offsets and complete coverage, independent category keys, and context-alias provenance. No inference was replayed by validation. The local attempt ledger contains 1,589 attempts, including window and diagnostic requests: 1,584 successful responses, three retained full-input HTTP errors and two guarded allocation interruptions followed by one identical recovery each. All ten candidates obtained complete-evidence results for all 57 documents.

## Private review and analysis-only artifacts

- [Private original-text comparison review](/private/tmp/hermione-decision-model-comparison-20261122/review.private.html)
- [Probability table CSV](/private/tmp/hermione-decision-model-comparison-20261122/probabilities.private.csv)
- [Raw probability matrix](/private/tmp/hermione-decision-model-comparison-20261122/probability-matrix.private.json)
- [Per-class cutoff curves](/private/tmp/hermione-decision-model-comparison-20261122/cutoff-curves.private.json)
- [Probability diagnostic bins](/private/tmp/hermione-decision-model-comparison-20261122/probability-diagnostics.private.json)
- [Offline provenance audit](/private/tmp/hermione-decision-model-comparison-20261122/audit.json)
- [Experiment directory and analysis instructions](/private/tmp/hermione-decision-model-comparison-20261122/README.md)

These private temporary files contain email evidence and should be preserved before system cleanup. Reanalysis reads saved files and makes no inference calls. No credentials, model weights or private extracted values belong in this repository report.

The immutable [private evidence archive](/private/tmp/hermione-decision-model-comparison-20261122/evidence-through-2b.private.tar.gz) contains 5,072 checksum-verified payload files, excluding credentials, environments and model weights. Archive size: 8,374,544 bytes; SHA-256 `12c5e78cfee89a56884d62d2503caa7de0bcfb739597848326c26b2c6d8420f4`. Configured-secret scanning passed. At completion, host memory pressure was normal, no model remained loaded, and Hermione readiness and its idle queue were verified. The selected base models remain cached for future use.
