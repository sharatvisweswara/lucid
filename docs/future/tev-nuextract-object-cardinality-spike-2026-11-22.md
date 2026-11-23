# Tev → NuExtract: object cardinality spike

**Result: the multiple-object template preserves multiple orders and their item groups on the controlled Amazon-style cases.** Single-object extraction correctly has a lower capacity: it can keep one order and all of that order’s items, but cannot represent several orders without discarding or conflating them. This is an isolated local spike, not a Hermione core change. Larger classifier testing was cancelled at the user’s request.

## What ran

- Classifier: cached `tev1:0.8b-mxfp8`, digest `c96262240cf8b0ab43f7bf28d70d7c90097aea66a1a9471331bb0a2890e4bf71`, native `/v1/systemone`, three independent category probabilities with cutoff 0.5. No argmax across categories. The 33 original-email classifications were reused by exact source hash; only 18 new synthetic documents were classified. One earlier native context error uses its saved window-max routing score as a labeled fallback.
- Extractor: existing `numind/nuextract3:Q4_K_M`, digest `d688f2bc1405353a3fbf8e48bbbff45a49c79f81a6111adc6d2a09739cebbf91`. Native `template`/`instructions`/`user` roles, thinking off, temperature 0, seed 17, two threads, 32,768 context and a 3,072-token output cap. This is the previously selected extractor, not a new larger decision-model test. No weights were downloaded.
- Control: Opus 5.5 via the same fixed OpenRouter/Amazon Bedrock route, no provider fallback, requested zero retention/no training. All51 object references were obtained in one pass. Twenty-eight responses used complete Markdown JSON fences; those wrappers were decoded offline with original strict outputs preserved. No control call was repeated.

The reference cost **$0.949476**. Cumulative known-plus-reserved accounting is **$2.492524/$3**, including prior experiment phases. New raw control fields are copied only from the same previously approved original-email cohort plus synthetic documents. No newer synced mail was uploaded.

## The two variants

Single-object output is `{class: object|null}`. Multiple-object output is `{class: [object, ...]}`. **Both allow arrays of children inside each object.** In the single variant, the requested parent is the first actual event of that class in source order. In the multiple variant, all distinct scoped parent events are requested. Repeated sections of one order should not create a second order.

| Registered class | Parent object | Nested children | Identity fields |
|---|---|---|---|
| Finance/commerce | Merchant order | Purchased items with name, SKU, quantity, unit price and line total | Merchant + order ID |
| Travel | Reservation | Passenger/transport/stay segments | Provider + booking ID |
| Engineering | Shipped project release | Components and changes | Project + version |

The broad finance category can apply to bank statements or other documents with no merchant order. In this spike its registered extractor intentionally returns no order for such cases. Adding another event kind belongs in registry definitions; the shared engine does not branch on finance, travel or engineering. Both variants receive the same complete text and the same selected class set; invocation order alternates by fixed input index.

A single outer class wrapper containing an orders[] list of per-order objects is equivalent to the multi-parent design here. The distinction is the cardinality of the identity-bearing event records, not the number of outer JSON wrappers. Parallel lists of IDs and ungrouped items were not tested.

## Data and reference coverage

The primary cohort is the same 33 retained original selected email bodies, deterministically converted to text with original sender metadata. It is not a generated summary. Attachments and other MIME parts are outside this spike. Source hashes match the previous experiment.

The separate 18 authored ordinary synthetic documents include six order scenarios, four reservation scenarios, three release scenarios, three multi-category bundles and two irrelevant documents. The order scenarios cover a single order with several items, two orders, a shared product name under two different orders, three orders and a repeated section of the same order. This is not representative production data or an independently human-reviewed held-out benchmark.

Opus returned 25 reference order objects and27 item records on the original emails, including one reference-marked multi-order email. It returned no reservation or release objects in that cohort. The synthetic reference exactly matched the authored 29 parents,48 children and334 non-null scalar values. All133 non-null natural-reference scalar strings occurred literally in the source; 5 of52 natural evidence quotations were not exact literal substrings. Literal occurrence alone does not establish the right entity or binding. Natural references remain provisional and need human review.

## Controlled Amazon-style cases

| Synthetic scenario | Single: matched parents / allowed target | Multiple: matched parents / all targets | Multiple: exact bound items / expected | Cross-order item swaps |
|---|---:|---:|---:|---:|
| Two orders, distinct items | 1/1 | 2/2 | 4/4 | 0 |
| Two orders sharing a product name | 0/1 | 2/2 | 3/3 | 0 |
| Three distinct orders | 1/1 | 3/3 | 5/5 | 0 |
| Repeated section of one order | 1/1 | 1/1 | 2/2 | 0 |

Abbreviated **actual output from the synthetic two-order case**, not a fabricated result or a real customer’s order:

```json
{
  "finance": [
    {
      "order_id": "114-4839201-5728406",
      "items": [
        {
          "name": "Ceramic Coffee Mug",
          "quantity": "2"
        },
        {
          "name": "Desk Notebook",
          "quantity": "1"
        }
      ]
    },
    {
      "order_id": "114-6120394-8502176",
      "items": [
        {
          "name": "USB-C Cable",
          "quantity": "1"
        },
        {
          "name": "Screen Cloth",
          "quantity": "2"
        }
      ]
    }
  ]
}
```

## Paired extraction results

The table uses the recorded, class-isolated value view with optional evidence annotations and numeric representation compatibility. Raw strict schema acceptance and lexical-only views remain available separately. Duplicate-key responses are excluded from admissible extraction, including the value-compatible view. Missing evidence never becomes fabricated evidence; IDs are never coerced. Values, prompts and raw model outputs are not rewritten.

| Cohort | Variant | ID-aligned parents / all reference parents | Exact bound children / all reference children | Correct scalar values / reference values | Predicted non-empty parents | Matched parents / allowed cardinality target |
|---|---|---:|---:|---:|---:|---:|
| Synthetic | single | 12/29 | 22/48 | 146/334 | 12 | 12/20 |
| Synthetic | multiple | 27/29 | 46/48 | 313/334 | 29 | 27/29 |
| Original emails | single | 21/25 | 17/27 | 75/133 | 26 | 21/23 |
| Original emails | multiple | 20/25 | 19/27 | 81/133 | 22 | 20/25 |

Single-object full-coverage losses include the intentional inability to represent additional parents. The capacity-target column measures only the first allowed object per class; it does not excuse choosing or merging a different object. Object alignment uses a unique exact primary ID where available, while merchant/provider/project text remains a scored field. If IDs collide, scoped matching is still required. Partial objects lacking an ID and unresolved scope collisions are included in unmatched counts rather than guessed into correspondence.

The complete reference arrays, duplicates, unmatched/partial objects, every child binding, scalar precision/recall, absent values, literal support and evidence are preserved per document. Zero observed swaps in the controlled cases is not a guarantee for all email layouts. Correctly copying an item string somewhere in the document is insufficient to establish its parent.

## Routing and extraction failures stay separate

The actual routed result uses only classes selected by Tev. A separate missed-route diagnostic runs NuExtract only for reference-positive object classes that routing omitted. These results are never silently added to the routed score. This distinguishes a classification miss from an extraction miss without replaying successful requests. The probability cutoff and alternative postprocessing can be explored from saved scores; changing the generation prompt would be a new experiment.

| Cohort | Variant | Routed ID-aligned parents | With separate missed-route diagnostic | Reference parents |
|---|---|---:|---:|---:|
| Original emails | single | 21 | 22 | 25 |
| Original emails | multiple | 20 | 21 | 25 |
| Synthetic | single | 12 | 13 | 29 |
| Synthetic | multiple | 27 | 29 | 29 |

Strict response conformance is recorded below. The original validator required every evidence annotation as well as data fields; omitted annotation keys or a JSON number where a verbatim string was requested therefore appear as strict failures. The value-only and numeric-compatible views disclose those differences separately. Genuinely malformed JSON, missing data structure or incorrect identifier types are not repaired. Three single-object responses repeated class keys (two travel cases and the multi-category bundle); these are rejected rather than silently accepting the last value. The pre-rejection last-wins analysis remains separately preserved for audit.

| Cohort | Variant | Recorded strict statuses plus duplicate-key audit |
|---|---|---|
| original_email | single | ok: 28, skipped_no_selected_classes: 5 |
| original_email | multiple | ok: 17, invalid_schema: 11, skipped_no_selected_classes: 5 |
| synthetic_ordinary | single | ok: 11, invalid_schema: 2, duplicate_json_keys: 3, skipped_no_selected_classes: 2 |
| synthetic_ordinary | multiple | ok: 12, invalid_schema: 4, skipped_no_selected_classes: 2 |

## Interpretation and next shape

**Use arrays of typed objects per extractable class as the common representation**, including the usual one-object case. An empty list means no extractable object; a one-element list handles the common case; several elements preserve distinct parents and their nested children. The shared runner stays generic and each class declares its fields, identity, child structure and semantic exclusions.

The routed multi-object variant recovered27/29 synthetic parents and46/48 exact children. The separate missed-route diagnostic recovered the remaining reference parents/children, reaching29/29 and48/48 with 334/334 reference values, but there were also **two additional unmatched order-shaped outputs in mixed documents**. That diagnostic is recall coverage, not perfect precision or the actual end-to-end routed result. Both extra outputs occurred in finance+travel bundles where the router omitted travel; reservation information entered the order-shaped output. Under this registry’s intended order/reservation separation these are wrong-kind candidates, not evidence of nonexistent source strings. This is not an isolated causal test of routing versus ontology wording.

The two omitted travel scores were0.488 and0.439 at the frozen0.5 cutoff. A lower travel cutoff would select those routes, but its other false-positive effects and a joint-generation counterfactual are not established by the separate diagnostic. All probabilities are saved for routing-only threshold analysis.

Consequently, the next registry should distinguish **extractable event types** such as commerce.order, travel.reservation and software.release from broad topic labels. Topic membership does not guarantee that a particular event schema is applicable. A generic empty/unknown result and explicit class/entity-kind validation should be part of every extractor contract. No finance branch in core is needed.

The natural emails were less clean than the controlled examples, and multi-object output did not dominate every natural-mail metric. The reference-marked multi-order email preserved three matching order IDs in the array variant, but scope display names and item interpretation disagreed with the reference. Its grouping remains a review item. Source occurrence, a correct ID and a confident topic score are insufficient to confirm all children or relationships.

## Execution and evidence

There were 97 NuExtract attempts, including 3 retained resource/transport interruptions. Request wall-time median was 7.86s; observed NuExtract allocation peaked at 3.63 GiB. These are client/allocator measurements, not process RSS, exclusive unified-memory use or a controlled kernel benchmark. The fixed 32K context and byte-token bound reserve the full output allowance without truncating source text.

Memory pressure and swap were monitored across requests. The guard stopped on critical pressure or sustained warning with at least 512 MiB swap growth. It also rejected concurrent unrelated models and an 8 GiB model-allocation ceiling. Failed attempts remained intact; only interrupted requests received identical bounded recovery after quiet windows. The regular backend sync ran normally; its models were allowed to expire rather than being forcibly unloaded. No wrong answer, malformed output or output-cap result was retried to improve its score.

All raw requests, responses, exact model digests, native usage/stop reasons, timing, pressure/swap/model-allocation samples, controls, gold, classifier decisions, coverage, analysis amendments and failures are private and outside Git. No application code, production DB, source credentials, runtime provider settings or factual associations were changed. The proposal remains a supervised extraction path: displayed values and inferred associations require confirmation before factual use.

- [Private side-by-side review with original text](/private/tmp/hermione-tev-nuextract-pipeline-20261122/review.private.html)
- [Executable isolated spike and offline analysis instructions](/private/tmp/hermione-tev-nuextract-pipeline-20261122/README.md)
- [All analysis views and per-case metrics](/private/tmp/hermione-tev-nuextract-pipeline-20261122/analysis.private.json)
- [Safe unconfirmed pipeline proposals](/private/tmp/hermione-tev-nuextract-pipeline-20261122/pipeline-proposals.private.json)
- [Offline provenance audit](/private/tmp/hermione-tev-nuextract-pipeline-20261122/audit.json)

Documentation consulted: [NuExtract3 native Ollama roles and structured templates](https://ollama.com/numind/nuextract3), [NuExtract template arrays and missing values](https://github.com/numindai/nuextract).

## Verification and retained packet

All32 isolated offline tests passed. The audit verified15 frozen files,51 unchanged source inputs,51 control request/response pairs, cached and new routing scores,97 NuExtract attempts and all three byte-identical resource recoveries. The JSON audit retained five malformed responses and three responses with duplicate class keys; neither is silently repaired into usable facts. Receipt lineage for all 94 completed local extraction responses is indexed by request/response hashes, including recovered attempts. At postflight, pressure was normal, no model remained loaded, and backend readiness and its idle queue were verified.

The [private evidence packet](/private/tmp/hermione-tev-nuextract-pipeline-20261122/evidence.private.tar.gz) contains1,473 checksum-verified payload files (1,330,822 bytes), excluding weights, environments and credentials. SHA-256: `6542cc3c5856a2878c6b9d5df577a1459549e1a06e968661454e361ce4240173`. Configured-secret scanning passed. The archive includes the pre-footer report snapshot and all raw evidence; this locator is external to avoid a self-referential checksum. Preserve this packet before temporary-directory cleanup.
