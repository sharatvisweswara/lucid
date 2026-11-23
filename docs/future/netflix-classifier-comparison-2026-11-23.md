# Netflix false-label classifier comparison

Comparison run 2026-11-22–23. **D3 4B is the strongest observed candidate for the
next local app trial.** It classified all eight screened documents correctly with
the deployed prompts and 0.5 cutoffs, and repeated that result at the app-selected
8K context. The live app still uses Tev 0.8B; no application policy, configuration,
source capture or database result was changed by this experiment.

## What was tested

The original source for the user-identified Netflix “Engineering AI Discover”
post is 14,476 characters including its source envelope, not its generated summary.
Its expected result is **none of the four active personal classes**. The current
app returned order 0.5282 and reservation 0.5445; broad travel itself was only
0.0779. No class is required to win.

The screen includes that original article, the user-identified original visa
email, and six separate authored ordinary controls: an order, hotel booking,
bank statement, dinner invitation, mixed order + booking, and an administrative
membership application. Expected sets, source hashes, class definitions and 0.5
cutoffs were frozen before collecting their respective arm's predictions. The
positive controls prevent a model that rejects everything from winning.

The primary arm changes only the selected model/runtime package. A second,
separately frozen diagnostic uses explicit questions and true/false criteria,
while retaining the same sources, definitions, expected labels and thresholds.
It tests clearer question wording plus the richer native interface together;
it does not isolate those two changes from each other. It is not a uniformly
better prompt: the original deployed wording wins for D3 4B.

## Results

“Correct / 8” means **the entire independent-label set matches** for that case,
not eight independent class decisions. There are four class scores per document.
The baseline arm reuses the existing app observations for the two named documents
only after matching their exact source hashes; all other observations are new.

| Model | Netflix labels, deployed prompt | Deployed prompt correct / 8 | Explicit questions correct / 8 |
|---|---|---:|---:|
| laya-multilingual-322m | finance, travel, commerce.order, travel.reservation | 1/8 | Not repeated |
| laya-english-421m | finance, travel, commerce.order, travel.reservation | 1/8 | Not repeated |
| laya-typed-421m | commerce.order | 3/8 | Not repeated |
| d1-omni-600m | None | 3/8 | 5/8 |
| tev1-0.8b | commerce.order, travel.reservation | 5/8 | 3/8 |
| kev-0.8b | None | 3/8 | 3/8 |
| strands-2b | None | 5/8 | 4/8 |
| d1-2b | None | 4/8 | 6/8 |
| d1-omni-2b | None | 2/8 | 5/8 |
| d3-2b | None | 4/8 | 5/8 |
| tev1-4b | None | 7/8 | 7/8 |
| kev-4b | None | 7/8 | 5/8 |
| d3-4b | None | 8/8 | 7/8 |
| pplx-flash-4b | None | 7/8 | 6/8 |

Three short-context Laya variants use complete, overlapping UTF-8 windows and
maximum-per-class aggregation. Question token overhead is measured first and
reserved in each window budget; the source coverage is audited. Their window
maxima are explicitly **uncalibrated** and amplify false positives. They are not
a clean full-input architecture ranking against the other models. Laya's full
article is not silently truncated and treated as a valid negative.

The other candidates submit the whole source, with native token counts below
working context limits. Explicit context aliases are scoped to the experiment;
all non-parameter weight layers match their pinned parents. No local score is
normalized across the four categories.

The three other 4B deployed-prompt runs each missed one case: Tev added finance
to the visa email, Kev added a reservation to the dinner invitation, and
Perplexity Flash missed the broad travel facet of the mixed order/booking.
D3's explicit-question variant added an order label to the hotel booking.

## D3 4B at the selected 8K setting

A separate runtime acceptance pass changed only D3's context parameter from
4,096 to **8,192** and retained the same eight inputs, instructions and cutoffs.
It again passed **8/8**, with correct object-routing decisions in every case.
This is not an independent held-out quality set or full-8K-input stress test;
the original Netflix source uses about 3,200 native input tokens.

| Source | Finance | Travel | Order | Reservation | Selected |
|---|---:|---:|---:|---:|---|
| Netflix article | 0.01130 | 0.00043 | 0.00227 | 0.00147 | None |
| Visa email | 0.31503 | 0.99303 | 0.02929 | 0.00457 | Travel |

Checkpoint: `d3:4b-mxfp8`. The metadata-only, no-inference alias
`hermione-d3-8k` is prepared with `num_ctx=8192` and `num_batch=128`, with the
same weight layers and parameters as the tested 8K alias. It is cached and ready
for a separately chosen live-model change. NuExtract and the summarization
model were not changed or invoked by this classifier experiment.

## Speed and memory

The matched six authored controls took median **7.78 seconds per document** for
D3 4B at 8K versus **1.64 seconds** for Tev 0.8B, approximately 4.7× longer. The
full Netflix article took D3 about **24 seconds**. These include local HTTP/model
admission and per-class load/release overhead; they are not warm-throughput or
universal model benchmarks. Each class is scored sequentially and every request
uses `keep_alive=0`, matching the app's conservative residency policy.

D3's peak Ollama-reported owned allocation was approximately **5.27 GiB**. This
is model/allocation metadata, not measured process RSS or exclusive physical RAM.
The 8K follow-up observed warning pressure transiently but **zero swap growth**.
Earlier larger-model runs also reached warning pressure: the first Tev 4B arm's
maximum swap growth was about 528 MiB and the D3 4K arm's about 390 MiB. No
critical-pressure event or declared resource-guard interruption occurred; the
sustained-warning-plus-swap conjunction did not trigger. These observations are
why the recommendation carries a real latency/memory tradeoff.

All inference was sequential, used shared cross-process model admission, and was
bounded by request/model time limits, an 8 GiB owned-allocation cap, critical
pressure detection and sustained-warning/swap checks. Raw resource samples,
failed attempts and recovery counts are retained; no resource recovery was needed.
No unrelated model was forcibly unloaded. After cleanup, backend readiness returned HTTP 200, system memory pressure was
normal (level 1; 63% reported free), and Ollama had no resident models. The live
classifier remained `hermione-tev-8k`, enabled with context 8,192.

## Size ceiling and stopping point

All ten previously tested sub-4B candidates were screened first. Because none
passed the frozen eight-case gate, four 4B-tagged candidates were provisioned,
with manifest and every downloaded layer size/hash verified. These 4B-tagged
packages fall within the authorized 4–8B tier; for example Tev's config declares
4.2B. Finding a passing 4B candidate avoided unnecessary 7–8B inference/downloads.

JAD 7B was considered and its metadata pinned, but its weights were not downloaded
or loaded. The advertised 8B Granite Switch package was excluded before download:
its fetched registry config reports **9.0B**, exceeding the requested ceiling.
No model above the requested tier was loaded, and no hosted inference was used.

Catalog/package references: [Tev1](https://ollama.com/library/tev1/tags),
[Kev](https://ollama.com/library/kev/tags), [D3](https://ollama.com/library/d3/tags),
[Perplexity Flash](https://ollama.com/library/pplx-decider-flash/tags),
[JAD](https://ollama.com/milkey/jad/tags),
[Granite's advertised 8B tag](https://ollama.com/ibm/granite4.1-switch/tags).
The fetched config/manifests—not rounded tag names alone—governed exclusion.

## Evidence, limits and next action

This is a targeted **eight-document regression screen**, with two user-identified
original sources and six authored controls. Eight correct cases support a
promising local model choice; they do not estimate corpus accuracy or calibrated
probabilities. Keep inspecting representative originals after any model change.
No thresholds were fitted to make a candidate win, no production promotion claim
is attached, and no engineering/work/release category was reintroduced.

The earlier [three-topic model comparison](decision-model-classification-comparison-2026-11-22.md)
used a different category contract, prompts, context/window policy and cohort;
its preference for small Tev does not contradict the new finer-class result.

Recommendation: use **D3 4B at 8K with the current class definitions and native
question format** for the next local trial, retaining sequential resource
admission and per-request release. The live app remains unchanged pending the
model choice; no pipeline refactor or new extraction schema is required.

All source-bearing evidence stays private outside Git. Native requests/responses,
source hashes and complete window offsets, per-class scores, diagnostics,
resource traces, pinned aliases/manifests, download verification and analysis code
are retained for reanalysis without repeating inference. Temporary aliases were
removed after copying their exact manifests; parent weights and the prepared
D3 alias remain cached. Cleanup's first helper misread an empty successful DELETE
response; observed state was reconciled and only remaining owned aliases removed.

- Audited observations: **208 document/model/arm results**, including two reused baseline observations.
- Native attempts retained: **1423**.
- [Probability CSV](/private/tmp/hermione-netflix-classifier-comparison-20261122/probabilities.private.csv).
- [Comparison summary](/private/tmp/hermione-netflix-classifier-comparison-20261122/comparison-summary.json).
- [Final coverage/raw-score audit](/private/tmp/hermione-netflix-classifier-comparison-20261122/final-audit.json).
- [Resource summary](/private/tmp/hermione-netflix-classifier-comparison-20261122/resource-summary.json).
- [Private evidence archive](/private/tmp/hermione-netflix-classifier-comparison-20261122/evidence.private.tar.gz): 6,655,213 bytes, 287 payload files; SHA-256 `d5241244073b31b4a7100b07101b107ca5f3315c27cc8fdf0c8f48c102c6e351`.
