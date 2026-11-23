# Can Liquid add a single reference or version beyond a parser?

November 21, 2026. **Across 48 new synthetic documents, adding Liquid after the parser recovered one additional correct booking reference and introduced one additional wrong booking reference.** The model correctly identified `PV-18` as the reissued locator despite an obsolete subject line. It also proposed `RM-309` for a Lyon stay when the document explicitly assigned that code to a different hotel in Rome. Both strings were present verbatim. Only the first answered the question.

The frozen parser plus source checks returned 15 correct and four wrong candidates. The parser with Liquid as a fallback returned 16 correct and five wrong. A subsequent offline repair to a parser boundary raised both correct counts by one and left the incremental result unchanged. **Keep the repaired parser as the experimental comparison baseline.** Its remaining false positives still need investigation before pilot use. These measurements do not support adding this model as a default fallback for the three fields.

The subsequent [matched NuExtract comparison](nuextract-single-field-comparison-2026-11-21.md)
reused these exact inputs and the repaired verifier. NuExtract retained
22 correct/five wrong candidates, versus Liquid's three correct/one wrong.
That stronger local candidate still made wrong-entity and ambiguity errors.

## What changed in this experiment

Each request asked for just one verbatim field or JSON null. The registered fields were the current merchant order reference, the travel booking reference, and the current shipped release version. Code then attached **every** exact source occurrence, Unicode code-point offsets and surrounding text. The model never supplied quotes. The same verifier checked parser and model candidates for whole-token matches, URL overlap, competing labels, disagreement with a detected label and high-risk passages. Failing a check withheld a candidate from the suggested results.

The corpus had 12 tuning and 48 test documents, with separate names, values and scenarios. Every test domain had nine answerable and seven unanswerable items. An independent Astra annotator received the 60 source texts and field policy without the author’s answers. The two annotations agreed on all 60 exact values or nulls and on supporting offsets for the non-null answers. Adjudication changed three null reasons from absent to ambiguous. The final test set had 27 answerable documents, 15 missing the field and six with unresolved alternatives. These are independently agent-reviewed, provisional synthetic labels. No human reviewed them.

## Held-out results

“Correct abstention” means the final method emitted nothing for an unanswerable document. For the verified model, those abstentions all came from code rejecting a string. All 72 model calls returned normally with the required JSON shape. The model itself returned a string on every one of the 48 test cases. Recall uses all 27 answerable documents as the denominator.

| Frozen method | Correct / wrong emitted | Correct abstentions / 21 | Emitted / 48 | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Parser before verification | 16 / 13 | 11 | 29 | 55.2% | 59.3% |
| Parser after verification | 15 / 4 | 18 | 19 | 78.9% | 55.6% |
| Liquid before verification | 3 / 45 | 0 | 48 | 6.3% | 11.1% |
| Liquid after verification | 3 / 1 | 20 | 4 | 75.0% | 11.1% |
| Verified parser, then verified Liquid on abstention | 16 / 5 | 17 | 21 | 76.2% | 59.3% |

| Domain, 16 documents each | Verified parser correct / wrong | Verified Liquid correct / wrong | Parser then Liquid correct / wrong |
| --- | ---: | ---: | ---: |
| Order reference | 5 / 2 | 1 / 0 | 5 / 2 |
| Booking reference | 6 / 2 | 2 / 1 | 7 / 3 |
| Release version | 4 / 0 | 0 / 0 | 4 / 0 |

The verified parser supplied 13 correct values the verified model missed. Two correct outputs overlapped, including the Unicode booking code `Rø-05`. Engineering model precision is undefined because it returned no verified engineering candidates. Equal-weight macro precision/recall were 82.1%/55.6% for the parser and 80.5%/59.3% for the combined method. Verified Liquid had 11.1% macro recall and undefined three-domain macro precision. These counts describe a small, balanced test, with no calibrated confidence estimates.

**What went wrong.** Of 45 wrong raw model answers, 34 had no exact source occurrence. Those consisted of 16 literal `"null"` strings, two decorated null strings, seven correct values with extraneous characters, and nine other unsupported strings. Of the eleven wrong literal answers, seven were irrelevant words. The other four selected a payment authorization, the wrong hotel, one of two equally current release versions, and a version inside an instruction. The verifier rejected 44 strings in total, including all 34 absent strings and four candidates because of competing values or explicit conflict. All three correct model values survived and their attached occurrences were current-event spans. The single surviving error was Rome’s genuine booking reference.

The parser also produced convincing-looking errors. It copied `PR-810` from the wrong merchant and `Z9Z9Z9` from a quoted template instruction. Its broad support for alphabetic references admitted the ordinary words `tell` and `box`. Conversely, the verifier discarded the correct released version `v2.0.0+osx-arm64.4` because the same source line mentioned a future prototype. Repeated, consistent values did pass, including two occurrences each of `BA-442`, `HZK04` and `v0.8.4`. An offset can establish what the source says at a location. Assigning that text to the right event remains a separate judgment. [Per-case outcomes](/private/tmp/hermione-lfm-single-field-obSwqZSn/per-example.tsv) · [Raw error taxonomy](/private/tmp/hermione-lfm-single-field-obSwqZSn/raw-error-audit.json)

## Parser repair and selection limits

After inference began, a code audit found that the engineering pattern for action words consumed whitespace before checking for the end of a label. It could miss a plain phrase such as “shipped v1.2.3.” The frozen scores above preserve that defect. A separately labeled offline calculation moved whitespace handling to the existing shared separator and applied the amended parser consistently to the stored candidates and fallback. No vocabulary, examples or model output changed. The repair recovered the exact release `01.002.3`. The verified parser then reached **16 correct / 4 wrong**, and the combined method **17 / 5**. The same tuning prompt won and the same two travel additions remained. [Offline repair results](/private/tmp/hermione-lfm-single-field-obSwqZSn/offline-sensitivity.json)

Two fixed model prompts were tested on the 12 tuning documents. Selection rewarded a correct verified candidate once and penalized a wrong one or a failed call three times. The short prompt returned two correct candidates and no wrong ones after verification. The contextual prompt returned five correct and one wrong. Their utility scores tied at two, and the predeclared fewer-errors rule selected the short prompt before any test prediction. This small, error-averse selection is part of the measured result. The unselected prompt was never run on test data.

## Runtime and reproducibility

The cached `LiquidAI/lfm2.5-350m:q4_0` (manifest `43a2444bf47a3f5afe3696c74d766e2c2c2a8f1157e15e127e3038c3f6dd125c`) ran through Ollama 0.30.7’s local generation endpoint. Registry layers were checked against the manifest. The run used 4,096 actual context, up to 128 output tokens, temperature zero and seed 17. The 24 tuning and 48 test calls took 13.90 s wall time. Cold request latency was 0.51 s and subsequent median was 0.16 s. Responses reported 83–157 prompt tokens and 8–21 output tokens. A single warm, in-process parser-and-verifier pass measured approximately 8 μs per document at the median, excluding I/O.

Ollama reported 280,494,079 bytes (267.5 MiB) of model allocation and device memory on the 24 GiB M4 Pro. Those unified-memory estimates overlap. The monitor identified the existing service, with no separately attributable runner RSS. All 144 samples showed normal host pressure and unchanged 7,255.56 MiB swap usage. No stop condition fired, and postflight found no resident model after natural expiry. External inference calls and provider charges were zero. [Prior Liquid comparison and upstream provenance](liquid-local-extraction-comparison-2026-11-21.md)

All 72 outgoing payloads were verified against their captured bytes. Ten offline tests checked source spans, repeats, conflicts, unsupported and wrong-event candidates, strict JSON parsing, test-data exclusion, elapsed-time guards and the isolated parser repair. The packet includes frozen sources/gold, blind review and adjudication, prompt selection, raw responses, input/output hashes, traces and full per-document metrics. [Evidence archive](/private/tmp/hermione-lfm-single-field-obSwqZSn/evidence.tar.gz) · [Reproduction instructions](/private/tmp/hermione-lfm-single-field-obSwqZSn/README.md)

For the next pilot gate, evaluate the repaired parser on new human-reviewed receipts, reservations and release notes, scoring wrong-entity matches and missed corrections separately. If the model is reconsidered specifically for reissue notices, test whether it recovers additional corrected references **without** admitting codes from other bookings. All candidates remain attributed suggestions, and any proposed association requires explicit user confirmation.
