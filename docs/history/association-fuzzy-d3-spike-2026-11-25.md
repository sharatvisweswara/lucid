# D3 fuzzy email-pair assessment spike

The user approved a local D3 spike on real email pairs, including likely matches
and plausible nonmatches, with results retained as suggestions for review. The
experiment is isolated in `scripts/association_eval/`; no application, extractor,
builder, confirmation policy, database schema or runtime configuration changed.

## Dataset and frozen protocol

A read-only, repeatable-read export froze **42 current retained email sources**
and their current source-supported saved fields where available. Original source
headers/text, not generated summaries or display titles, are model evidence. No
missing MIME part, attachment, archive or provider body was fetched.

**31 pair families / 57 views:**

- Ten previously personally confirmed order pairs, plus six provisional likely
  matches with overlapping explicit source references.
- Ten plausible nonmatches with similar merchant/item/template features and
  disjoint explicit source references.
- The 26 order controls each receive original-reference and explicitly
  both-reference-hidden views: 52 views total. Hiding is a controlled intervention
  on real emails, not naturally absent identifiers. Every nested copied order
  reference is ablated; original source envelopes remain unchanged.
- Five natural sparse/non-commerce views include pet purchase/delivery themes,
  same-provider appointments, duplicate-like application results and an ambiguous
  temporary-to-final application sequence. No natural missing-ID positive order
  pair is claimed without evidence.

Selection, source hints and provisional review cutoffs were frozen before model
inference. None of those labels, personal confirmation decisions or document UUIDs
are supplied as model hints. Both A/B orders get independent same-object,
different-object and sufficient-evidence yes/no judgments. Model inputs plus the
question are conservatively capped at 7,000 UTF-8 bytes in the existing 8K context.
54 views retain the full available source after URL removal; three natural cases
use explicit excerpts. All hidden-ID order views retain full available text.

The relation rubric is data (order/application/appointment definitions), not
source/finance branching in Hermione core. This is document-pair existence, not
object-by-object alignment, group merging or candidate-retrieval recall.

## Local run

- **342/342 successful judgments**, zero failed attempts or recovery reruns.
- Cached alias `hermione-d3-8k`, digest
  `3bda269d53f51cf72f3c899067ad18d6e89544ae4118d230b5cd36b4d656a8e8`,
  unchanged before/after. Context **8,192**; Ollama **0.40.17**; MLX runner,
  MXFP8 package, model metadata reports 4.5B parameters (D3's 4B family).
- Runtime **471.054 seconds**, median request **1.337s**, p95 **2.075s**, maximum
  **6.147s**. Native input usage **841–1,958 tokens**, well below context capacity.
- One question per request, sequentially, using the existing shared model-admission
  lock and interactive priority. No application transaction spans inference.
  Request-local 30-second residency avoids repeated cold loads; no global model
  setting, download, hosted inference or new dependency is involved.
- Preflight memory headroom 56%; detailed samples ranged **22–38% free**. Sampling
  began around judgment 40 after a private `select.py` filename collision with
  Python's standard library was repaired. No memory admission pause was needed;
  transient peaks before sampling are not claimed to be measured. Model-reported
  residency was about 5.63 GB; this was not a GPU utilization benchmark.

## Findings

Median native **same-object score**, averaging A/B orientations within a view:

| Controlled order views | Likely same (16) | Plausible different (10) |
|---|---:|---:|
| Original references | 0.999 | 0.005 |
| Both references hidden | 0.472 | 0.228 |

The hidden-ID ranges overlap substantially: likely-same means **0.145–0.760**,
nonmatch means **0.005–0.644**. There is ranking signal, with no clean cutoff
established. Many retained merchant emails contain only broad item categories;
removing identifiers removes much of their identifying evidence. This result is
not a general claim about the model on richer email/receipt pairs.

The predeclared conservative review tag requires same >=0.8, different <=0.2 and
sufficient >=0.8 in both orientations. Of the 26 hidden-ID views, **25 need more
evidence and one is order-sensitive**; none become a strong-match review tag.
All 16 original-reference positive order controls receive possible-match tags.
The independent sufficiency question is conservative even for several explicit
nonmatch controls whose different-object scores exceed 0.9. Keep raw judgments
separate; the combined tag is not a calibrated probability or a production gate.

Across all 57 views: 17 possible-match review tags (mostly identifier controls),
36 more-evidence tags, two order-sensitive views and two likely-different tags.
The largest direction delta is **0.381**. One changes same-object judgment;
another changes sufficiency. No repeated-identical-input variance experiment was
run, so the directional diagnostic is not a complete stochastic-variance study.

Natural cases: distinct-date appointments are strongly separated; duplicate-like
application results are possible matches. The temporary-to-final application
sequence has high different-object and low sufficiency scores; lack of an explicit
identity bridge keeps it unresolved. This illustrates why a generic ID inequality
must not be generalized across identifier roles/lifecycles or relation types.

## Review, integrity and limitations

Every output suggestion is `review_only`, `may_confirm=false`. Original disjoint
source identifiers remain a hard identity guard even if an ablated view scores
high. Scores were not passed into production policies or the decision writer.
The complete selected-source/effective-observation export and all relationship/
analysis counts matched before/after: current ten personal confirmations and the
exact-reference permission remain unchanged. Backend readiness passed afterward.

Ten pair families have prior personal confirmation; other hints are provisional
source labels. Templates, sources and pair views repeat. This is a purposive
workflow spike, not representative accuracy, independently held-out gold or proof
that natural missing-ID matching is solved. The common hidden marker may itself
influence results, and both-ID removal is harder than some one-sided cases. No
synthetic emails, fake positive counterpart or hosted reference labels were added.

Private review packet, originals, exact model inputs, all raw responses, usage,
input/rubric fingerprints, resource samples and receipts are retained under
Hermione Application Support `Experiments/association-fuzzy-d3-20261125`.
`README.md` summarizes findings; `review.md` and `pairs.md` support individual
review. Analysis can be revised without any additional inference.

Eight standalone protocol/analysis tests pass, covering recursive ID ablation,
URL removal before JSON encoding, source-order symmetry, omission/byte budgets,
score/token validation, review abstention and refusal of changed raw input hashes.
Ruff/format/diff checks pass. Early preparation failures (natural no-ID controls,
JSON-escaped newline URL removal, temporary filename collision and a test fixture
field) were repaired before interpreting results; no model run was repeated.

Recommendation: use the observed signal to prioritize human fuzzy review and
collect adjudication on richer/naturally or one-sided-ID-sparse pairs. Keep exact-ID
automation unchanged. Production model-assisted association integration, threshold
calibration and any new confirmation permission require separate scoped work.
