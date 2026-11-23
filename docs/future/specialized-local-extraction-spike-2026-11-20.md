# NuExtract3 local extraction experiment

November 20, 2026, Pacific time. **Native extraction worked on one synthetic finance receipt. NuExtract3 copied all eight field values and supplied zero of the eight requested source quotes.** The resource guard ended the second request, a travel booking, before Ollama returned a response. Engineering, the 48-document replay, the 12-document challenge and the cached Qwen comparison remain unmeasured. Keep the local extractor selection open for the supervised pilot.

Follow-up: the [November 21 LFM2.5-350M comparison](liquid-local-extraction-comparison-2026-11-21.md)
includes this matched receipt and completes the exposed multi-class fixtures for
LFM. It adds no NuExtract inference or multi-class quality claim.

The later [matched single-field NuExtract run](nuextract-single-field-comparison-2026-11-21.md)
completed 72 calls without a memory stop and measured finance, travel and
engineering reference/version copying. Those results use a narrower contract;
the original multi-field extraction experiment below remains incomplete.

## What actually ran

| Item | Observed result |
| --- | --- |
| Hardware and runtime | Apple M4 Pro, Mac16,7, 24 GiB unified memory, Ollama server 0.30.7, Python 3.15.0 |
| Artifact | `numind/nuextract3:Q4_K_M`, GGUF qwen35 4.21B, Q4_K_M, bundled 334M BF16 vision projector |
| Manifest SHA-256 | `d688f2bc1405353a3fbf8e48bbbff45a49c79f81a6111adc6d2a09739cebbf91` |
| Weight SHA-256 | `123abacbcec47f574f5fed8640a650c2092bd7d7207d043148b11056bd5b771f` |
| Projector SHA-256 | `9a506ce43544691f4f56f1533768f43e1887ef69b8cd74b2e7a46c4d9a155a01` |
| Provisioning | 3,384,386,487 bytes across six declared blobs, including 2,708,803,456 model bytes and 675,569,184 projector bytes. Pull plus independent cache verification took 97.46 s. The manifest and all six sizes/digests matched. |
| Request bounds | One at a time, 4,096 context, at most 1,024 output tokens, two CPU threads, temperature zero, fixed seed, thinking disabled, 20-second residency. Deadline 120 s per request, one hour total and at most 80 requests. |
| Calls and elapsed time | Two local requests, one completed, one guard cancellation, zero retries. Client time 7.28 s and 2.82 s respectively, 10.10 s combined. No other model generated predictions. |
| Data and scope | Synthetic text only. An in-chat Astra worker ran the experiment. All scripts, fixtures, raw outputs and monitoring stayed in the temporary experiment directory. The work used the existing Ollama service and no inference providers, API keys, private documents or Hermione database. |

The registry configuration contains no explicit minimum Ollama version. NuMind supplies its GGUF and an Apache-2.0 license. The locally verified Go template implements the custom roles and switches to structured mode on receipt of `template`. A real request using `template`, `instructions` and `user` returned the requested class, fields and quote maps. The optional example, continuation and image paths were outside this run. The other quantizations and the 131,072-token default context have different resource requirements. [NuMind’s Ollama tag](https://ollama.com/numind/nuextract3:Q4_K_M) · [Original model card](https://huggingface.co/numind/NuExtract3) · [GGUF model card](https://huggingface.co/numind/NuExtract3-GGUF) · [Pinned-tag registry endpoint](https://registry.ollama.ai/v2/numind/nuextract3/manifests/Q4_K_M)

## Native response and source evidence

The first input was an explicitly labeled synthetic order receipt. Its template used an enum for role, `date-time` for date, lexical strings for money and identifiers, and a separate verbatim quote for every field. The request asked for a literal supporting passage including the field label or enough context to identify it. The returned JSON contained exactly one claim.

| Field | Model value | Returned source quote |
| --- | --- | --- |
| Role | order | null |
| Scope | tuning-scope-0 | null |
| Reference | TF-700 | null |
| Name | TuningFinance00 | null |
| Date | 2026-10-01 | null |
| Status | confirmed | null |
| Amount | `"120.37"` | null |
| Currency | USD | null |

The raw output was valid JSON with the expected keys and all eight exact values. Hermione’s experiment requires a quote for every non-null field. The raw model response itself contained the eight nulls. The adapter preserved them and recorded eight validation errors. This case produced no extra claim, wrong amount, wrong currency or wrong identity. It contained zero gold-null fields, so it provides no measurement of appropriate abstention. A single output cannot distinguish the effects of template design, model behavior or quantization.

The server reported normal completion, 441 prompt tokens, 127 output tokens and 337 UTF-8 bytes of assistant content. Its 7.20 s total included 4.37 s loading, 0.64 s prompt evaluation and 2.19 s generation. The response was well below the output cap. `requests.jsonl` records that complete source and `raw.jsonl` records the returned body. The aggregate prompt count alone cannot certify exact input-token preservation. The travel attempt returned no token counts, stop reason or warm latency.

| SHA-256 for first finance case | Digest |
| --- | --- |
| Native template, exact UTF-8 | `f114e0b3ff8e2fa42327bb91af18b1182c34ad0791e13bcdcdbb2f657d080fc1` |
| Synthetic source, exact UTF-8 | `9c50198f4feb21d7aa0e28f46f29558dc1e9c2bdf5c2ab3e1d74fd64e4b40c8c` |
| HTTP request bytes | `545753300add2a07bbf1348228988aaf1320d85debf7514280faa7c99c7e3ba2` |
| HTTP response bytes | `65fd0bea201f42c0632e42ef1159055b8ee95c82266f891989aed8069bbbea3e` |
| Assistant content, exact UTF-8 | `4a0b7e1282e8a71029ceaa7a4490636a14dd1b303e8a16cab041b88c6c96b306` |

## Resource stop and cleanup

Warning level 2 existed during preflight and at the empty-residency inference baseline. At inference start, existing host swap use was 10,067.56 MiB. Every one of 20 subsequent resource samples read level 2. The last sample marked 10.137 real seconds of continuous observation at that level and 11,530.69 MiB swap use, a 1,463.13 MiB increase. The predeclared stop required both at least ten elapsed seconds and at least 512 MiB growth. Existing swap alone did not trigger it.

During both requests, Ollama’s residency API identified the exact model digest, 4,096 actual context, and 3,134,623,579 bytes (2.92 GiB) for both estimated model allocation and VRAM. On this unified-memory host those figures must not be added. The process sampler produced no positively matched child runner PID. Consequently no independently attributed runner RSS or peak physical Metal working set is available. Client RSS was excluded. The API estimate stayed below the separate 8 GiB ceiling. The observations establish the shared-host guard condition, without isolating the model’s share of swap growth or demonstrating an OOM.

The supervisor terminated and reaped the experiment’s HTTP client. The model’s short residency expired naturally. A postflight loopback check found no loaded models, the original service remained up, and the disk cache retained the verified Q4 weights and projector. No app was closed, upgraded or restarted. At this worker’s first empty-residency check, host pressure still read 2 with 11,547.06 MiB swap in use. A later coordinator reading found level 1 with the same swap use. That recovery does not establish readiness for a full batch.

## Frozen evaluation and offline replay

Before any prediction, the protocol froze the inputs, gold, source markers, null policy, registered templates, first probe pair, matching and stop policy. The registry supplies one field map per requested class. A single adapter wraps each map in `fields` and `quotes` and emits generic claims. Oracle class selection isolates extraction. The 12 new challenge cases each specify a domain to test, including three non-applicable documents. The prior 48 cases are exposed replay. The three prior zero-label rows in the proposed local protocol would request all three classes as an abstention check. Positive counts and source difficulty vary by domain.

| NuExtract stage | Planned | Dispatched | Completed | Observed quality |
| --- | ---: | ---: | ---: | --- |
| Stratified diagnostic tuning | 6 | 2 | 1 | Single finance example above. Travel interrupted. |
| Exposed replay | 48 | 0 | 0 | 357 non-null fields and 11 null slots untested |
| Fresh challenge | 12 | 0 | 0 | 69 non-null fields and 19 null slots untested |
| Optional cached Qwen challenge | 12 | 0 | 0 | Specialist completion prerequisite unmet |

There were four new synthetic examples per domain, one non-applicable and one multi-event case in each. They cover forwarded superseded terms, BHD scale, missing currency/date/reference, escaped tracking URLs, different travelers and repositories, and conflicting versions or booking states. The 66-case input SHA-256 is `249f9316fbd7d82742838cda95bf44572c4eaba7687f18f77a90dcec4eda57c8`. These are agent-authored provisional labels. The specialist has no all-domain macro result, non-finance quality estimate, generalization result or association score. The evidence packet explicitly tracks every incomplete row.

**Archived hosted responses only.** Offline replay used the earlier Qwen3.6-35B-A3B outputs already on disk. Both two-stage methods still have 357 exact non-null values, 357 predictions, 357 gold fields and 11 correct nulls in 48 schema-valid items under their original validator. An additional audit checks whether the returned quote covers a registered field marker inside the matched event and has no indistinguishable occurrence in another source region. It reconstructs event regions from visible record boundaries, avoiding the old last-occurrence anchor. It conservatively rejects ambiguous short quotes, including the shared scope in the finance-and-hotel item. This gives an auditable sufficient condition for support on these controlled examples. Different equally sufficient wording can be missed. Its failures should not all be interpreted as hallucinations.

| Archived extraction method | Finance supported | Travel supported | Engineering supported | Micro supported | Macro supported | Extra claims |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Schema then verify | 101/137 | 92/125 | 95/95 | 288/357 | 82.4% | 0 |
| Open facts then align | 101/137 | 106/125 | 95/95 | 302/357 | 86.2% | 1 all-null finance claim |

The previous routing stage missed fields and returned 351 of 357. A classifier such as Laya or a native decision endpoint would select classes. NuExtract3 generates fields and potential evidence. The frozen association builder then consumes claims and proposes relationships. In both archived oracle runs, scoped-reference matching produced nine gold links and zero wrong ones. Weighted matching produced nine gold links and four wrong ones. These are synthetic proposal counts. Every proposed association, including a unique exact match, still requires user confirmation before factual retrieval. The present run supplied no local end-to-end comparison. [Prior hosted experiment](openrouter-knowledge-extraction-spike-2026-11-17.md) · [Prior local experiment](local-model-knowledge-extraction-spike-2026-11-17.md)

## Next supervised-pilot gate

1. Start a fresh bounded run on a quieter M4 with normal pressure, stable swap and no active unrelated model. Keep this run’s stop receipt and the same guards. Validate PID-to-runner observation alongside Ollama’s device-allocation estimate. Exercise a finance, travel and engineering tuning example first. Require returned output from each before spending on the replay.
2. Use tuning examples alone to compare the existing native template with a version that asks for event-specific source passages and independently verifies their locations. Measure quote support and exact money/identity values together. A repeated name or amount needs enough event context to distinguish revisions and neighboring events. A passage absent from the source cannot support an extracted field.
3. Freeze the choice before the 48-item replay and the 12 newly authored challenges. Report per-domain exact precision/recall, nulls, duplicates, severe amount/currency/identity mistakes, schema validity, supported quotes, cold/warm latency, and resource stops. Use the same 12 challenges for cached Qwen if the specialist completes within the original budgets. Only then select an extractor for a supervised review cohort.
4. If the existing Q4 model repeatedly crosses the host guard, two separately scoped candidates are NuMind’s smaller MIT-licensed Qwen2-VL-based 2B generator and GLiNER2’s schema-based span extraction. The former tests whether a smaller model fits the same device. The latter can return source spans and needs explicit tests for event grouping, revisions, and normalized values. Neither was loaded or evaluated here. [NuExtract 2.0 2B](https://huggingface.co/numind/NuExtract-2.0-2B) · [GLiNER2](https://github.com/fastino-ai/GLiNER2)

## Reproducibility

The [self-contained evidence packet](/private/tmp/hermione-specialized-extraction-IOqNsT6B/evidence.tar.gz) and [experiment directory](/private/tmp/hermione-specialized-extraction-IOqNsT6B) are machine-local temporary artifacts. The directory includes the executable standard-library harness, frozen synthetic gold, source-marker annotations, full native requests/raw outputs, per-example statuses and byte hashes, 20 resource samples, model verification and postflight receipts, per-class/macro scores and a full payload integrity manifest. The weights remain in the existing Ollama model cache. Ten deterministic tests passed offline, covering native role/template types, monetary precision, invalid outputs, explicit nulls and empty extra claims, repeated/stale quote evidence, frozen data integrity and elapsed-time/resource guards. Replaying the scoring and tests requires neither model inference nor network access. [Offline instructions](/private/tmp/hermione-specialized-extraction-IOqNsT6B/README.md)
