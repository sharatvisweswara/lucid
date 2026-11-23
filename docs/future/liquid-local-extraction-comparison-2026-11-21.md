# Liquid LFM2.5-350M local extraction comparison

November 21, 2026, Pacific time. **Liquid’s 350M model fit comfortably on this Mac, but the supervised pilot still needs a different approach to evidence-backed extraction.** On 12 synthetic challenge documents, the model returned 23 non-null values. Three were exact against 69 expected values. Only two had quotes supporting the right event and field. On 48 more explicitly labeled replay documents, 166 of 175 emitted values were correct against 357 expected. High precision on labeled records concealed substantial omissions.

## Measured comparison

The first three local rows below use the corrected Ollama generation endpoint. “Exact / emitted / expected” counts non-null fields after one-to-one matching within each oracle-supplied class. Nulls count separately. “Supported” also requires that a literal quote identify the correct field in the correct event. The archived Qwen methods each used two model stages. All results are synthetic. NuExtract has a matched result for only the first receipt.

| Extractor and cohort | Documents attempted / normal completions | Exact / emitted / expected | Field precision / recall | Supported / emitted |
| --- | ---: | ---: | ---: | ---: |
| Liquid, six diagnostic tuning documents | 6 / 6 | 16 / 16 / 43 | 100% / 37.2% | 0 / 16 |
| Liquid, exposed labeled replay | 48 / 47 | 166 / 175 / 357 | 94.9% / 46.5% | 0 / 175 |
| Liquid, exposed challenges | 12 / 12 | 3 / 23 / 69 | 13.0% / 4.3% | 2 / 23 |
| Archived Qwen3.6-35B-A3B, schema then verify, same replay | 48 / 48 | 357 / 357 / 357 | 100% / 100% | 288 / 357 |
| Archived Qwen3.6-35B-A3B, open facts then align, same replay | 48 / 48 | 357 / 357 / 357 | 100% / 100% | 302 / 357 |

All comparisons use the previously frozen provisional labels. A quote must cover the annotated field marker within its matched event and must have no indistinguishable occurrence in another event region. On labeled replay, a bare date can be correct and literal while falling short of the marker requirement. This conservative measure is a lower bound on clearly attributable evidence in these fixtures. [Prior hosted results](openrouter-knowledge-extraction-spike-2026-11-17.md) · [NuExtract experiment and grounding rules](specialized-local-extraction-spike-2026-11-20.md)

**Matched finance receipt.** NuExtract3 Q4_K_M copied 8/8 fields, including `TF-700` and `"120.37"`. All eight evidence quotes were null. Liquid Q4_0 supplied 2/8 fields through the working schema endpoint, `TuningFinance00` and `USD`. Six fields including price and reference were null. Its two quotes were `TuningFinance` and `}}]`. The first omits the full name and the second is absent from the source. None of these ten correctly copied field values across both models passed the evidence check. The prior NuExtract run ended during its travel request. Its performance across the three domains remains unmeasured.

## Corrected Liquid results by domain

| Cohort / class | Exact / emitted / expected | Precision / recall | Correct nulls / gold null slots | Supported |
| --- | ---: | ---: | ---: | ---: |
| Replay finance | 44 / 48 / 137 | 91.7% / 32.1% | 4 / 7 | 0 |
| Replay travel | 77 / 79 / 125 | 97.5% / 61.6% | 1 / 1 | 0 |
| Replay engineering | 45 / 48 / 95 | 93.8% / 47.4% | 3 / 3 | 0 |
| Challenge finance | 2 / 12 / 22 | 16.7% / 9.1% | 3 / 10 | 1 |
| Challenge travel | 0 / 2 / 25 | 0% / 0% | 0 / 3 | 0 |
| Challenge engineering | 1 / 9 / 22 | 11.1% / 4.5% | 0 / 6 | 1 |

Equal-weight macro field precision/recall was 94.3%/47.0% on replay and 9.3%/4.5% on challenges. Macro supported-quote precision was 0% and 6.5% respectively. The model returned literal quotes for 66/175 replay and 12/23 challenge values. Strict checks credited the merchant `Kelp Books` and the release date `2026-11-15` in the challenges. Both also passed the row-level field/quote consistency check. That gives **0/357 replay and 2/69 challenge fields** meeting the full evidence criterion. Correct-null counts require an explicitly empty/null output in a matched claim.

All 12 challenge responses and 47/48 replay responses conformed to the JSON schema. Only 10/12 and 13/48 also paired each present value with a present quote and each absent value with an absent quote. Three of the ten challenge rows and six of the thirteen replay rows passing that pairing test contained no non-null values. The incomplete replay response, `test-12-0`, returned HTTP response bytes with `done:false`, no stop reason and no token counts. It supplied zero eligible claims and remains in the denominator.

| Corrected claim outcome | Replay | Challenge |
| --- | ---: | ---: |
| Emitted claims / one-to-one unmatched claims | 57 / 17 | 12 / 10 |
| All-null claims / identical same-document copies | 15 / 0 | 3 / 0 |
| Multi-event documents with correct claim count | 1 / 5 | 0 / 3 |
| Non-applicable documents emitting claims | 2 / 3, one other response incomplete | 2 / 3 |

An unmatched claim can be an extra event, an empty record, or a claim with no correct field to match. These counts overlap. On the challenge ledger, Liquid returned one claim for two debits, omitted both amounts and lost the JPY event. Across the challenges it recovered 0/3 gold amounts, 1/3 currencies and 0/9 references. On the Fern Press order it filled `EUR` from tracking metadata and returned part of the URL as a reference. The two-booking notice produced one claim with traveler `Rowan` as the name and `Fern Hotel` as the location. A forwarded release draft yielded superseded `v2.0.0` in place of current `v2.0.1`. On replay it used historical `OLD-000` instead of `LF-706`. [Per-example results](/private/tmp/hermione-lfm-extraction-q4ppISPX/generate-phase/per-example.tsv) · [Individual identity, date and money errors](/private/tmp/hermione-lfm-extraction-q4ppISPX/generate-phase/severe.json)

## Why two endpoints were tested

The initial frozen run compared ordinary chat with the same chat request plus an Ollama JSON Schema on six tuning rows. The variants produced byte-identical assistant text for each pair, usually fenced arrays with different keys from those requested. The preregistered tie-break selected the schema variant before the 48 replay and 12 challenge calls. All **72 chat calls returned normally, with zero contract-valid responses**. A separate diagnostic stripped a single code fence, inspected explicitly named keys, kept the oracle class where unambiguous, and discarded conflicting duplicate-key values. This recovered 182 correct values among 251 emitted from 357 expected on replay, and 18 among 71 from 69 expected on challenges. None had an unambiguously linked, supported field quote. This after-the-fact inspection never replaces the frozen scores.

Eight controls tested the local stack. Chat returned the identical prose `A blue kite rose.` with no format, JSON mode and a schema requiring a unique marker. The generation endpoint given the same instructions and schema returned the required marker. Two system-message sentinels showed chat could receive changing instructions. An exact finance retransmission reproduced the chat output. The final control sent the same source, system instructions, schema and generation settings through the generation endpoint and obtained the expected claim shape. Curl’s outgoing-body traces matched the serialized bytes on all eight controls. The observed endpoint difference isolates the failed integration path on this installation. Its underlying implementation cause remains undetermined.

The corrected phase froze all 66 request hashes before inference. Only the endpoint and corresponding `system`/`prompt` representation changed. The same tuning rows led the run, then the same 48 replay and 12 challenge documents followed without edits. All previously used data, including the challenges, were exposed by this point. Every corrected outgoing payload matched its recorded hash and its corresponding chat payload’s semantic inputs, including the complete source. Gold values and evidence markers stayed out of the prompt. The transport correction had a separate 70-call, 15-minute limit. **146 local requests were dispatched in total**, comprising 72 chat calls, 8 controls and 66 corrected calls. There were 145 normal completions and one incomplete response. No other model ran in this experiment.

## Model and host

Liquid AI describes LFM2.5-350M as a general-purpose, text-only model for tasks including structured extraction. The existing cached artifact was `LiquidAI/lfm2.5-350m:q4_0`, family LFM2, 354.48M parameters. The five cache blobs totaled 219,310,661 bytes. Their sizes and SHA-256 hashes were independently verified, including manifest `43a2444bf47a3f5afe3696c74d766e2c2c2a8f1157e15e127e3038c3f6dd125c` and model blob `85e32858daafad55b7bcd6b97a1343ee0661188e8036f9862d14d6b563142f50`. The tag contains a ChatML template, system message, params and no license layer. Upstream publishes LFM Open License v1.0. [Ollama tag](https://ollama.com/LiquidAI/lfm2.5-350m:q4_0) · [Model card](https://huggingface.co/LiquidAI/LFM2.5-350M) · [Upstream license](https://huggingface.co/LiquidAI/LFM2.5-350M/blob/55e5a53e8637c4522a0577040fe68682db3fbbb6/LICENSE)

Ollama 0.30.7 ran on a 24 GiB Apple M4 Pro. Requests used 4,096 context, at most 1,024 output tokens, two CPU threads, temperature zero, seed 17, and 20-second residency. Each request had a 90-second deadline. The pinned model’s residency API reported 280,494,079 bytes (267.5 MiB) for both allocation and device memory at 4,096 actual context. The reported figures describe shared unified memory. Separate runner RSS was unavailable. The original chat run took 30.73 s wall time, 1.34 s for its cold request and 0.38 s median for subsequent requests. The corrected phase took 36.66 s, 0.77 s cold including 0.35 s load, and 0.47 s median thereafter. Its 65 completed responses used 231–473 prompt tokens and 10–384 output tokens, median 118 output tokens. Exact input truncation telemetry was unavailable. Never compare these local latencies directly to archived two-stage hosted measurements.

Host pressure stayed normal throughout both measured batches. Corrected-phase swap use stayed at its 9,749.69 MiB baseline. The guard checks critical pressure immediately, ten elapsed seconds of warning plus 512 MiB swap growth, and an 8 GiB per-model allocation ceiling. The model expired naturally, Ollama’s loaded-model list was empty at postflight, and the disk cache remained. This work accessed synthetic fixtures only and used the existing service and standard-library harness.

## Pilot decision

The subsequent [single-field copying test](liquid-single-field-copying-spike-2026-11-21.md)
completed the narrower experiment proposed below. Adding Liquid recovered one
extra correct reference and introduced one extra wrong reference. It did not
establish a useful default fallback over the repaired parser.

Keep Liquid out of the generic evidence-backed extraction role with this prompt. Its low resource cost makes **one narrower trial** reasonable. Test single-field copying from known labeled records against deterministic parsing, with a required exact, unique source span. On labeled replay, the model copied 30/50 dates, 15/18 locations and 13/14 versions with no wrong emitted values for those fields. On challenges the corresponding counts fell to 1/5 dates, 0/4 locations and 0/3 versions. A fresh independently labeled cohort with missing fields, repeated values and revisions should determine whether it adds coverage over the parser without increasing wrong-field candidates. This is a proposed test, not a deployment decision.

Oracle classes bypassed classification. The unchanged association builder proposed zero of nine reference relationships from the corrected replay claims under both exact and weighted rules. Any future proposed relationship requires explicit user confirmation. [Evidence archive](/private/tmp/hermione-lfm-extraction-q4ppISPX/evidence.tar.gz) · [Offline reproduction instructions](/private/tmp/hermione-lfm-extraction-q4ppISPX/README.md)
