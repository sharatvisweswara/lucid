# Isolated entity-quality spike

This directory does not change Hermione's pipeline, graph, configuration or
scheduled work. It compares cached local Llama 3.2 3B and NuExtract3 Q4_K_M on
identical original-source model views, with and without URLs. D3 4B at 8K supplies
an additional class-guided NuExtract arm. No hosted inference or download occurs.

The 2026-11-23 cohort is 24 retained documents: 18 emails, five RSS articles and
one file. Known delivery/Netflix/visa regressions are included; the remainder are
fixed-hash selections across original-length quartiles. This natural sample is
not independent human gold. Stored legacy entities are historical context, not a
controlled rerun with model/prompt/source provenance.

All source text, per-document outputs and exact model requests/responses belong
in a private directory **outside Git**. Only generic harness code and authored
unit fixtures belong here. The collector used for the run is retained alongside
private evidence; it reads the application database in read-only mode and never
refetches a source or queues work.

## Method

Primary comparison is a 2 × 2 design: model × original/URL-free view. Shared
semantic instructions request name, type, role and a short source quote. Llama
uses native JSON schema; NuExtract uses its native template/instructions roles.
Those interfaces are documented differences, not an architecture-only benchmark.

The fifth arm adds selected class summary profiles to NuExtract's URL-free input.
When no class is selected, that request is byte-identical to the generic clean
arm and is reused with an explicit raw-request reference. It is not presented as
an independent repeated sample. The generic entity task runs regardless of class
selection, so classification misses cannot eliminate all entity candidates.

A maximum 16,000-byte view is chosen **before** URL removal, so raw and clean arms
cover the same original spans. Twenty-one documents fit completely. Three use
explicitly marked beginning/middle/end excerpts; this spike makes no whole-source
recall claim for them. The full source is retained privately. URL removal maps
kept characters to original offsets, retains link labels and preserves ordinary
email addresses and message IDs. URL detection precedes clipping, preventing
tracking fragments from leaking through excerpt edges.

Source quotes can map to multiple original spans after URL/Markdown removal.
Those transformations are disclosed; disjoint spans are never mislabeled as a
single contiguous original quote. Omission markers cannot become evidence.
Grounding validates occurrence, not semantic type, role, identity or factual truth.
The isolated analyzer explicitly flags entities whose only source occurrences
are inside URLs. No candidates are published to the actual graph.

## Run and reanalyze

From the project root, using a populated protected private directory:

```sh
.venv/bin/python -m unittest discover -s scripts/entity_spike -p 'test_*.py' -q
.venv/bin/python scripts/entity_spike/prepare.py --private-dir /private/tmp/PRIVATE_STUDY
.venv/bin/python scripts/entity_spike/run.py --private-dir /private/tmp/PRIVATE_STUDY
.venv/bin/python scripts/entity_spike/analyze.py --private-dir /private/tmp/PRIVATE_STUDY
```

Preparation freezes source views, protocol and harness hashes before inference.
Do not repeat an already settled run to improve a score. Offline analysis does
not load models and can be repeated against retained raw outputs. Schema-invalid,
output-capped or semantically wrong answers are not retried for quality.

The runner is specific to this Mac's local Ollama and known walkthrough API
container. It uses that backend's cross-process model-admission lock from a
separate short-lived process; it performs no persistent application write.
All requests are sequential with `keep_alive=0`. It bounds requests and total run
time, stops for critical memory pressure, sustained warning plus 512 MiB swap
growth, or over 8 GiB owned model allocation, and permits one resource-interrupted
continuation with exact successful-request caching. It waits boundedly for a
quiet window and never forcibly unloads unrelated models.

## Recorded development correction

The first URL sanitizer incorrectly interpreted angle-bracket email addresses as
HTML tags. It was stopped after five D3 classifications, **before any entity
inference**, corrected and covered by regression tests. That attempt, its frozen
inputs/harness, raw responses and resources remain in the private evidence
folder. The amended run starts fresh; no old classification is reused with a
changed source. Model view selection and the remaining semantics were unchanged.

## Resource and template amendments

The full-cohort D3 guidance pass was stopped after nine complete classifications:
swap grew substantially while warning pressure was intermittent, so the original
sustained-warning-plus-swap guard was not sufficient. The resumed extractor run
adds a 512 MiB absolute swap-growth stop. It reuses those nine exact-source D3
results, reports the remaining 15 guidance cases as unavailable, and does not
load D3 again. The main two-model × URL intervention comparison retains all 24
inputs; guidance is a separately limited paired subset, not a 24-document result.

The initial NuExtract adapter also used descriptive strings for category fields.
Some outputs copied the role placeholder. After inspecting the official native
[template example](https://ollama.com/numind/nuextract3), the adapter was corrected
to use `verbatim-string` for copied name/evidence and native choice lists for
entity type/role. The preliminary descriptive-template run is preserved in
`attempt-v3-descriptive-template`. The corrected adapter is a separately recorded
protocol amendment; it repeats only NuExtract requests. All exact Llama requests
and cached D3 results are reused. Wrong answers are not silently repaired or
selectively rerun under the same protocol.
