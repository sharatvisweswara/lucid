# Tune document classification prompts

Hermione can search for better wording for each class in the document-understanding registry. GEPA proposes changes using a reflection model called through DSPy. The configured SystemOne decision model scores each candidate on labeled source text. The output is a JSON report for review. Model weights, class cutoffs and the running application's registry stay under your control.

## Run the sample

From the worktree root, point Hermione at the SystemOne-enabled Ollama server used by document understanding. The server must have the configured classifier with its expected context size. Set the reflection model to an installed chat model on a local OpenAI-compatible endpoint. The two models can run on different servers.

```sh
export UNDERSTANDING_BASE_URL=http://127.0.0.1:11434
export UNDERSTANDING_CLASSIFIER_MODEL=hermione-d3-8k
export UNDERSTANDING_CLASSIFIER_CONTEXT=8192
task prompt:tune -- examples/prompt_tuning/documents.jsonl \
  --reflection-model qwen3:8b --reflection-base http://127.0.0.1:11434/v1 \
  --budget 80 --seed 17 --output /tmp/hermione-prompts.json
```

Use a fresh output path for each run. The task installs DSPy 3.1.3 and its pinned GEPA dependency in a uv overlay. First use requires package access. The reflection endpoint receives training excerpts, expected class decisions and model outputs. With application model admission enabled, the normal database connection is required for the classifier.

## Prepare data and interpret the report

The sample includes 14 synthetic documents across train (6), validation (4), and test (4). Each JSONL row supplies a unique document ID, split, source text and the complete set of applicable registry IDs. An empty label list is a reviewed negative. Include hard negatives and overlapping classes such as an order and a reservation in the same document. Keep variants from the same thread or template in one split. The loader rejects repeated IDs and repeated text across the entire file.

Training examples provide feedback for individual definitions. Validation ranks candidates by the fraction of documents whose **entire label set** matches. A tie with the original wording retains the seed. The test split is evaluated after selection. Search budget counts document evaluations in GEPA, checked between batches. Each evaluation can make multiple native calls per class and window. Held-out evaluations and reflection calls are additional.

The classifier uses the spike's URL-stripped source view, window size, maximum native probability across windows and inclusive per-class cutoff. It evaluates model decisions independently of provider-declared classes. Missing scores and incomplete window coverage abort the run.

Compare `test.baseline` and `test.selected` in the report. Per-class TP, FP, FN and TN counts show which error changed. Each held-out row records the expected labels, predicted labels and native scores. Four test rows demonstrate the workflow. Use a larger representative holdout for an adoption decision. To adopt a reviewed definition, edit its `ClassSpec.definition` and bump the class revision in `src/hermione/understanding/registry.py`. Review extraction behavior too, since extraction also consumes that definition.

The [2026-11-23 real-source study](../history/classification-prompt-tuning-2026-11-23.md)
used this interface with an Opus/OpenRouter reflection callable, recorded D3
responses and resource guards. It also used a custom Finance-only evaluator with
`1 - squared score error` to rank wording when pass/fail validation was already
perfect; this does not change the CLI's exact-match objective. Confidence fitting
and correct class decisions are reported separately. The adopted Finance wording
reflects the user's clarified money/billing/financial-account scope; the longer
generated rewrite was retained for comparison rather than deployed.

## Use the optimizer for another task

Import `optimize` and `Observation` from `hermione.prompt_tuning.search`. Supply named seed instructions, train and validation sequences, a candidate evaluator, and a reflection callable. The evaluator runs your target model or service, scores its response in [0, 1], and returns feedback for every named instruction. For example, given rows with `text` and `expected_queue` fields and an existing `route_ticket(instruction, text)` function:

```python
from hermione.prompt_tuning.search import Observation, local_reflector, optimize

def evaluate(prompts, row):
    queue = route_ticket(prompts["routing"], row.text)
    return Observation(
        score=float(queue == row.expected_queue),
        inputs=row.text,
        output={"queue": queue},
        feedback={"routing": f"Expected queue {row.expected_queue}, predicted {queue}."},
    )

result = optimize(
    {"routing": "Assign the ticket to the team that owns the request."},
    train_rows, validation_rows, evaluate,
    local_reflector("qwen3:8b", "http://127.0.0.1:11434/v1"),
    budget=80,
)
print(result.best_candidate["routing"])
```

Run the focused tests, including a scripted GEPA search, with:

```sh
uv run --with dspy==3.1.3 pytest --noconftest tests/test_prompt_tuning.py
```
