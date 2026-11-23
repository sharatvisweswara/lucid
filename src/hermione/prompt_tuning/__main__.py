"""Offline document classifier prompt search."""

import argparse
import asyncio
import hashlib
import json
from importlib.metadata import version
from pathlib import Path

from hermione.prompt_tuning.classification import DecisionTask, load_cases, report
from hermione.prompt_tuning.search import local_reflector, optimize
from hermione.understanding.runtime import LocalRuntime


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--reflection-model", required=True, help="Installed Ollama chat model tag"
    )
    parser.add_argument("--reflection-base", default="http://127.0.0.1:11434/v1")
    parser.add_argument("--budget", type=int, default=80)
    parser.add_argument("--seed", type=int, default=17)
    args = parser.parse_args()
    if args.output.exists() or not args.output.parent.is_dir():
        parser.error("Choose a new output filename in an existing directory")

    with asyncio.Runner() as runner:
        runtime = LocalRuntime()
        task = DecisionTask(runtime, runner)
        splits = load_cases(args.dataset, task.classes)
        dataset_hash = hashlib.sha256(args.dataset.read_bytes()).hexdigest()
        if args.budget <= len(splits["validation"]):
            parser.error("Budget must exceed validation size")
        reflect = local_reflector(args.reflection_model, args.reflection_base)
        metadata = runner.run(runtime.check_classifier())
        result = optimize(
            task.seed,
            splits["train"],
            splits["validation"],
            task.evaluate,
            reflect,
            budget=args.budget,
            random_seed=args.seed,
        )
        scores = result.val_aggregate_scores
        winner = result.best_candidate if max(scores) > scores[0] else task.seed
        baseline = report(task, task.seed, splits["test"])
        selected = baseline if winner == task.seed else report(task, winner, splits["test"])
        artifact = {
            "version": 1,
            "classifier": metadata,
            "reflection_model": args.reflection_model,
            "packages": {name: version(name) for name in ("dspy", "gepa")},
            "dataset_sha256": dataset_hash,
            "split_sizes": {k: len(v) for k, v in splits.items()},
            "random_seed": args.seed,
            "budget": args.budget,
            "metric_calls": result.total_metric_calls,
            "validation_exact_match": scores,
            "cutoffs": {key: spec.cutoff for key, spec in task.classes.items()},
            "seed_prompts": task.seed,
            "selected_prompts": winner,
            "test": {"baseline": baseline, "selected": selected},
        }
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(artifact, indent=2, allow_nan=False) + "\n")
    print(f"Held-out exact match: {baseline['exact_match']:.1%} -> {selected['exact_match']:.1%}")


if __name__ == "__main__":
    main()
