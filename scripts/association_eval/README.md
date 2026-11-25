# Isolated D3 pair-assessment spike

This directory is an experiment harness, not a production association builder,
permission or decision writer. It makes no connection/confirmation changes.
Private selection manifests, original emails, model inputs and raw scores stay
outside the repository.

The 2026-11-25 run freezes 31 real email-pair families from 42 retained email
sources, yielding 57 views: 26 original-reference controls, 26 explicit
both-reference-hidden interventions and five naturally sparse/non-commerce
cases. Ten pair families have existing personal confirmations; other source
reference/appointment/application labels are preliminary hints. Merchant
families/templates repeat. This is neither a random sample nor independent gold.

## Inputs and safeguards

- `selection-spec.json`: private pair IDs, document IDs, relation, selection
  stratum, preliminary hint/basis, bounds and predeclared review bands.
- `sources.json`: read-only source snapshot, current supported saved observations,
  confirmation provenance and baseline counts. The run's source export uses a
  repeatable-read **READ ONLY** database transaction. No missing body or attachment
  is fetched. Source display titles and generated summaries are not input.
- `prepare.py` freezes all exact model states in `dataset.json`, verifies source
  reference controls and current personal confirmations, and rejects URL/reference
  leakage. URL removal precedes JSON serialization; reference ablation covers all
  nested copies. The unmodified original envelopes remain saved separately.
- Each model state plus its independent question is capped at 7,000 UTF-8 bytes,
  conservatively reserving part of the existing 8,192-token context for wrappers.
  Overlong source evidence is explicitly excerpted. Native token usage is saved
  and must remain below the context limit. There is no silent context increase.
- `run_d3.py` asks independent same-object, different-object and sufficient-evidence
  questions, in both A/B orientations. It uses the existing `LocalRuntime` and
  model admission lock with interactive priority. It permits local endpoints
  only, holds no application data transaction during inference, allows two
  attempts/request, and has a 900-second run deadline.
- The existing D3 8K alias is used with request-local 30-second residency; no
  download or global model setting change is needed. A host monitor can create
  the private `pause` marker to stop admission while memory headroom recovers.
  Resume checks the same dataset and classifier metadata; earlier raw failures
  remain in the evidence.
- A shared hidden-reference marker is itself a possible model cue. Both-ID
  ablation is harder than some one-sided missing-ID cases and is reported
  separately from natural missing IDs. No positive natural missing-ID order
  pair is claimed solely from source selection hints.

## Run / reanalyze

Use the project environment and keep private artifacts in a mode-0700 directory:

```
PYTHONPATH=src .venv/bin/python scripts/association_eval/prepare.py /private/run
# Run inside the backend environment to share its model-admission lock:
# python run_d3.py /private/run
PYTHONPATH=src .venv/bin/python scripts/association_eval/analyze.py /private/run
PYTHONPATH=src .venv/bin/python -m unittest discover -s scripts/association_eval -p 'test_*.py'
```

The inference runner expects `protocol.py` beside it. The actual frozen run
retains its executed scripts, model digest, input/rubric fingerprints, every raw
response, token usage, durations and host resource samples. Do not pass secrets
through command-line arguments or copy operator files into the experiment.

Analysis never invokes a model. It verifies frozen input/rubric hashes, preserves
incomplete/error evidence, computes direction effects and descriptive review tags,
and writes `review.md`, `pairs.md`, `analysis.json` and `review-suggestions.json`.
Every suggestion has `action=review_only` and `may_confirm=false`. Different
original source IDs remain a hard identity guard even when the hidden-ID model
scores are high. Review cutoffs are not calibrated probabilities or permission to
publish a fact. Keep future production policy changes separate from this spike.
