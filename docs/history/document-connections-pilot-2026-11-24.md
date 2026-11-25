# First supervised document-connection pilot

The user approved the concrete 24-document cohort with “Run it” on 2026-11-24.
The frozen cohort was analyzed locally and bounded matching completed. Individual
user review remains next; **no suggestion was confirmed, rejected or deferred by
the assistant**.

## Scope and execution

- Exactly **24 new current-policy analysis runs**, all within the frozen cohort;
  no analysis run outside it was created during the run. No whole-library
  backfill, missing email body/archive fetch or source enrollment was started.
- Sixteen new-review order-event examples and eight known development/standalone
  checks. These are current retained originals, including a non-email article;
  original bytes and evidence generations were verified unchanged afterward.
- Existing local D3 alias `hermione-d3-8k` at **8,192 tokens**, NuExtract3 Q4_K_M
  multi-object extraction and llama3.2:3b summaries/named-entity work. Exact cached
  digests, raw outputs and original-source envelopes are retained privately.
  No model download, hosted inference or configuration/context expansion occurred.
- API/worker restarted with only the approved cohort and the existing hard caps:
  25 objects/job, 50 candidate observations/object, ten visible suggestions/object
  per page, and **50 unique suggestion pairs**. No new worker was added. One
  document was admitted at a time; native jobs/admission control remained in use.
- A private pre-pilot database dump (7,642,971 bytes) and prior operator file were
  retained before changing only association settings. The ordinary backend and
  source services remain running. Matching stays enabled for this exact cohort
  so the user can review suggestions and apply corrections.

## Results

**24/24 succeeded operationally, with no stage failure or recovery rerun.** Wall
clock was **808.759 seconds (13 minutes 29 seconds)**; summed document analysis
was 768.886 seconds. Median document time was 28.223 seconds, range
24.184–77.623 seconds. This is observed local performance, not an estimate for
unseen long documents or another workload.

- **10 current suggestions**, all from supported scoped references; **zero
  confirmed projections and zero review decisions**. All participants belong to
  the approved cohort. The confirmed-only reader is empty.
- **22 order objects** across 20 order-classified documents; 12 Finance memberships
  and one Travel membership. Memberships are independent and can overlap.
- The visa-topic check returned Travel without a reservation object. Both
  non-travel appointment checks and the unrelated article returned none of the
  current classes. These are development observations, not fresh human gold.
- Three unsupported status values, one unstated amount role and one unstated
  event-date role were withheld/flagged by validation. One summary used the
  existing source fallback; 23 were not flagged by that limited check. “Not
  flagged” does not establish correctness.
- Eight documents reached the separate **named-entity candidate cap**, despite
  successful stage status. Their coverage flags and raw outputs are retained;
  no claim of exhaustive named-entity coverage is made.
- No candidate/pilot matching cap was reached, no ambiguous-identity or
  missing-scope object was held, and **zero matching objects remain pending**.
  Documents without an eligible counterpart remain unmatched.

A preliminary descriptive audit of retained original text outside URLs found six
buckets of Amazon-shaped lexical references, giving ten potential document pairs.
All ten have suggestions. This is a coverage diagnostic, not validated merchant
scope, object grouping, pair identity or an accuracy/recall score. Similar titles
in the selection hints also included different order IDs; those were not merged.
No inference or factual decision was performed by this audit.

## Resources and read boundary

Across 117 samples, host memory-pressure free percentage ranged **23–65%**. Finer
five-second sampling began after the first twelve documents and observed all
three approved models, including the heavier stages. No headroom pause, model
failure, VM outage or queue stall occurred. Model residency bytes, process CPU/RSS
and backend/worker/Postgres samples are private evidence; this was not a GPU
utilization benchmark.

After completion, readiness was healthy, with zero running/due jobs. The
association capability is enabled, while the canonical confirmed-only read and
confirmed table remain empty. Suggestions did not enter the factual graph or
Ask context. Original bytes/generations were unchanged, and no automatic
connection, transitive group, entity merge or spend aggregation was created.

## Review and limits

The private run directory is under Hermione Application Support:
`Pilots/document-connections-20261124/runs/20261124-215101`. It contains the frozen
approved manifest, pre-run backup, before/final raw reports, model inventory,
resource samples, coverage, suggestions, source-reference diagnostic, results and
`review.md`. Private titles, identifiers and source content are not committed.
Temporary driver/resource processes have finished; normal app/backend remain up.

The user can open Suggestions, compare both originals and choose Confirm
connection, Not related or Later. Unmatched documents also need review for omitted
objects/counterparts. Existing merchant templates overlap prior work, so this is
not an independent held-out accuracy benchmark. The live pilot exercised exact
reference suggestions only; fuzzy cases and the reservation builder retain their
synthetic contract evidence but no new real-data acceptance. No genuine retained
reservation pair was manufactured or capture expanded to find one.

Phase 5's analysis/generation is complete; its human adjudication and review-effort
assessment remain open. Do not widen the cohort, tune on it as an untouched test
set, enroll Teller/Privacy or promote suggestions automatically. All code was
already merged as `f38f437`; this run changes only approved local configuration,
analysis/proposal data and documentation. Nothing was pushed or published.
