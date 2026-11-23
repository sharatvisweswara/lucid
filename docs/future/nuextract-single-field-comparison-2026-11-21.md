# NuExtract3 versus Liquid on single-field copying

November 21, 2026. **NuExtract3 copied the exact current value on all 27 answerable documents. Liquid LFM2.5-350M copied three.** The harder question for NuExtract was when to leave the field empty. It returned a source string for 18 of 21 documents that had no unique answer. Every one of those strings occurred in the document.

After the same source checks, NuExtract produced **22 correct and five wrong** candidates, compared with Liquid’s **three correct and one wrong**. Adding NuExtract only where the repaired parser abstained recovered six more correct fields and added four wrong ones. Liquid’s corresponding additions were one correct and one wrong. On this cohort NuExtract merits a supervised trial for suggesting a single candidate with its passage. The wrong-entity and ambiguity errors preclude automatic acceptance.

## The paired test

The two models saw the same 12 tuning and 48 evaluation texts, field definitions, instruction variants, and string-or-JSON-null output contract. An order reference, booking reference or release version was requested per document. The code copied every exact occurrence and its context. Gold values and offsets were used only by the scorer. The 60 documents were synthetic, authored by one agent and independently annotated by another Astra agent. They had already been used in the Liquid experiment, so the comparison measures differences on the same exposed sample. It does not estimate production accuracy.

Before NuExtract ran, offline replay reproduced every archived Liquid per-case outcome, verifier decision and occurrence span using the repaired parser. Each model got its supported native interface. Liquid used Ollama’s generation endpoint and a JSON Schema. NuExtract used its chat template with `{"value":"verbatim-string"}`, the identical instruction text, and the unaltered document as its user message. Both models had the same context, output and sampling settings. The parser, verifier, scoring and tuning utility were fixed before any NuExtract prediction. [Matched Liquid experiment](liquid-single-field-copying-spike-2026-11-21.md) · [NuExtract model and native template](https://ollama.com/numind/nuextract3:Q4_K_M)

| Method on 48 test documents | Correct / wrong emitted | Correct abstentions / 21 | Answerable left empty / 27 | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Repaired parser with source checks | 16 / 4 | 18 | 10 | 80.0% | 59.3% |
| Liquid raw | 3 / 45 | 0 | 0 | 6.3% | 11.1% |
| NuExtract raw | 27 / 18 | 3 | 0 | 60.0% | 100% |
| Liquid with source checks | 3 / 1 | 20 | 24 | 75.0% | 11.1% |
| NuExtract with source checks | 22 / 5 | 16 | 5 | 81.5% | 81.5% |
| Verified parser, then Liquid on abstention | 17 / 5 | 17 | 9 | 77.3% | 63.0% |
| Verified parser, then NuExtract on abstention | 22 / 8 | 14 | 4 | 73.3% | 81.5% |

“Answerable left empty” counts actual abstentions on answerable documents. A wrong nonempty answer hurts recall but does not count as an empty field. Liquid emitted a string on every test case, including 16 literal `"null"` strings and two decorated null placeholders. Thirty-four of its 48 strings had no exact occurrence. NuExtract emitted 45 strings, all literal, and three genuine JSON nulls. Its 18 raw errors included choosing one of two live values, selecting a stale version or another entity’s identifier, and copying from an instruction or URL. No raw NuExtract error involved inventing an absent string.

### Results by requested field

Each domain had 16 documents, nine answerable and seven unanswerable. Each entry gives correct / wrong emitted candidates. The full table includes abstentions, reasons and source spans for every document. [Per-document comparison](/private/tmp/hermione-nuextract-single-field-Slgs3JkC/matched-test.tsv)

| Method | Order reference | Booking reference | Release version |
| --- | ---: | ---: | ---: |
| Repaired verified parser | 5 / 2 | 6 / 2 | 5 / 0 |
| Liquid raw | 1 / 15 | 2 / 14 | 0 / 16 |
| NuExtract raw | 9 / 5 | 9 / 6 | 9 / 7 |
| Verified Liquid | 1 / 0 | 2 / 1 | 0 / 0 |
| Verified NuExtract | 7 / 1 | 8 / 3 | 7 / 1 |
| Parser then Liquid | 5 / 2 | 7 / 3 | 5 / 0 |
| Parser then NuExtract | 7 / 3 | 8 / 4 | 7 / 1 |

## Where the differences came from

- **The six correct NuExtract additions** were order identifiers `MX/05α` and `Marais–007`, booking locators `T9Q7MN` and `PV-18`, and release versions `3.8.1+musl.02` and `2026.11-r03`. The latter examples depended on prose such as “pushed … to stable” or “marked … as its released build.” Both models recovered `PV-18` from a reissued booking with an obsolete subject line.
- **The four wrong additions** were posting ID `CE-440` when the merchant order reference was missing, `QX411` when two rooms had distinct active references, Rome’s `RM-309` when the requested Lyon booking had no known locator, and dependency version `v12.1.0` when the focal project’s version was unannounced. Both models made the Rome/Lyon error. A fifth wrong verified NuExtract answer, `Z9Z9Z9` inside a quoted instruction, was already a parser error.
- **The verifier withheld five correct NuExtract answers.** It found the ordinary word `tell` as a competing label for `R8K04`, treated an old code and replacement `OM-0430B` as competing labels, preferred a forwarded example over `BXY2G`, withheld current `v9.3.10` alongside its withdrawn predecessor, and blocked `v2.0.0+osx-arm64.4` because a prototype appeared on the same line. These are losses from the shared filter. It also withheld 13 of NuExtract’s 18 wrong answers. All occurrences of the 22 retained correct answers matched the current-event annotations.
- **Parser-first preserved four known parser errors**, including `tell`, `box`, the wrong merchant’s `PR-810` and the quoted `Z9Z9Z9`. The fallback never replaces a parser answer. Verified NuExtract alone had the same 22 correct outputs and three fewer wrong outputs on this sample. Changing the precedence rule would need independent evaluation.

A useful next gate is a human-reviewed batch containing matched positive/negative pairs for multiple live events, other-entity identifiers, superseded references and embedded instructions. Measure recovery of the six kinds of missed fields above alongside wrong suggestions per reviewed document. Display the full passage and competing occurrences for review. Any association still requires explicit user confirmation.

## Memory, timing and reproducibility

Five one-second-spaced preflight readings showed empty residency, normal pressure and stable swap use of 7,247.56 MiB on the 24 GiB M4 Pro. NuExtract then ran **72 requests**, 24 tuning and 48 evaluation, with no retries or controls. Both tuning variants produced six verified correct and one wrong answer, tied on the preregistered utility and selected the shorter variant before request 25. All 72 returned normally and passed strict decoding. No model was loaded for the archived Liquid replay.

| Observation | NuExtract3 Q4_K_M | Earlier Liquid Q4_0 |
| --- | ---: | ---: |
| Ollama reported model allocation | 3,134,623,579 B (2.92 GiB) | 280,494,079 B (267.5 MiB) |
| First request, model initially nonresident | 4.06 s | 0.51 s |
| Median subsequent request | 0.68 s | 0.16 s |
| Wall time, 72 calls | 54.69 s | 13.90 s |
| Prompt / output token ranges | 120–188 / 6–21 | 83–157 / 8–21 |

Both used Ollama 0.30.7, 4,096 actual context, at most 128 output tokens, temperature zero, seed 17 and two CPU threads. NuExtract’s 4.21B-parameter GGUF uses Q4_K_M and includes a vision projector in the cached package. Liquid’s 354.48M-parameter artifact uses Q4_0. Filesystem caches and other host activity were uncontrolled. The results give the cost of these two local configurations on the observed runs. They do not isolate a model-only speed effect.

NuExtract’s first request took 3.56 s to load and returned `LO-0031` correctly. All 222 pressure samples remained normal. Swap ranged from 7,239.56 to 7,247.56 MiB. No guard fired. The API also reported 2.92 GiB device allocation, which overlaps the model allocation on unified memory. Separate runner RSS was not established. The verified disk weights remained cached and the model expired naturally. Postflight found no loaded model, normal pressure and 7,239.56 MiB swap use.

The experiment used pinned NuExtract manifest `d688f2bc1405353a3fbf8e48bbbff45a49c79f81a6111adc6d2a09739cebbf91` and archived Liquid manifest `43a2444bf47a3f5afe3696c74d766e2c2c2a8f1157e15e127e3038c3f6dd125c`. The packet includes both models’ raw predictions, test cases with independent annotations, freeze receipts, native request traces, the common verifier, per-document scores, resource readings and integrity hashes. No private inputs, cloud inference or new downloads were used. [Evidence archive](/private/tmp/hermione-nuextract-single-field-Slgs3JkC/evidence.tar.gz) · [Offline reproduction instructions](/private/tmp/hermione-nuextract-single-field-Slgs3JkC/README.md)
