import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from hermione.prompt_tuning.classification import Case, DecisionTask, load_cases, report
from hermione.prompt_tuning.search import optimize
from hermione.understanding.registry import definitions

SAMPLE = Path(__file__).resolve().parents[1] / "examples/prompt_tuning/documents.jsonl"


def test_splits(tmp_path):
    splits = load_cases(SAMPLE, definitions())
    assert [len(rows) for rows in splits.values()] == [6, 4, 4]
    broken = tmp_path / "duplicate.jsonl"
    first = SAMPLE.read_text().splitlines()[0]
    broken.write_text(
        first + "\n" + first.replace("train-order", "another").replace("train", "test")
    )
    with pytest.raises(ValueError, match="duplicate"):
        load_cases(broken, definitions())


def test_decision_task():
    class Runtime:
        async def classify(self, text, specs):
            assert "https://" not in text
            assert specs[0].definition == "new definition"
            return {"answers": {s.id: {"noul": 0.5 if s.id == "finance" else 0.1} for s in specs}}

    with asyncio.Runner() as runner:
        task = DecisionTask(Runtime(), runner)
        prompts = {**task.seed, "finance": "new definition"}
        case = Case("x", "source https://example.org", frozenset({"travel"}))
        result = report(task, prompts, [case])
        assert result["exact_match"] == 0
        assert result["per_class"]["travel"]["fn"] == result["per_class"]["finance"]["fp"] == 1
        assert definitions()["finance"].definition == task.seed["finance"]


def test_invalid_runtime_aborts():
    async def classify(text, specs):
        return {"answers": {spec.id: None for spec in specs}}

    with asyncio.Runner() as runner:
        task = DecisionTask(SimpleNamespace(classify=classify), runner)
        with pytest.raises(ValueError, match="invalid_probability"):
            task.evaluate(task.seed, Case("x", "example", frozenset()))


def test_gepa_search_with_scripted_reflection():
    pytest.importorskip("gepa")
    from hermione.prompt_tuning.search import Observation

    reflections = []

    def evaluate(candidate, example):
        passed = candidate["instruction"] == "fixed"
        return Observation(
            float(passed),
            example,
            {"correct": passed},
            {"instruction": "Answer with the word fixed."},
        )

    def reflect(prompt):
        reflections.append(prompt)
        return "```\nfixed\n```"

    result = optimize(
        {"instruction": "baseline"}, ["first"], ["second"], evaluate, reflect, budget=10
    )
    assert reflections
    assert result.best_candidate == {"instruction": "fixed"}


@pytest.mark.parametrize("validation_scores", [[0.5, 0.5], [0.5, 1.0]])
def test_cli_keeps_test_out_of_search(tmp_path, monkeypatch, validation_scores):
    import json
    import sys

    from hermione.prompt_tuning import __main__ as cli

    output = tmp_path / "report.json"

    class Runtime:
        async def check_classifier(self):
            return {"model": "fixture"}

        async def classify(self, text, specs):
            return {"answers": {spec.id: {"noul": 0} for spec in specs}}

    def search(seed, train, validation, evaluate, reflect, **kwargs):
        assert all(row.id.startswith("train-") for row in train)
        assert all(row.id.startswith("validation-") for row in validation)
        return SimpleNamespace(
            val_aggregate_scores=validation_scores,
            total_metric_calls=8,
            best_candidate={**seed, "finance": "candidate"},
        )

    monkeypatch.setattr(cli, "LocalRuntime", Runtime)
    monkeypatch.setattr(cli, "optimize", search)
    monkeypatch.setattr(cli, "local_reflector", lambda *args: None)
    monkeypatch.setattr(cli, "version", lambda name: "test")
    monkeypatch.setattr(
        sys,
        "argv",
        ["tune", str(SAMPLE), "--reflection-model", "fixture", "--output", str(output)],
    )
    cli.main()
    artifact = json.loads(output.read_text())
    assert (artifact["selected_prompts"]["finance"] == "candidate") == (validation_scores[1] > 0.5)
    assert len(artifact["test"]["baseline"]["cases"]) == 4
    assert artifact["test"]["baseline"]["exact_match"] == 0.25


def test_reflection_failure_aborts_search():
    pytest.importorskip("gepa")
    from hermione.prompt_tuning.search import Observation

    def reflect(prompt):
        raise ConnectionError("offline")

    def evaluate(prompts, row):
        return Observation(0.0, row, {}, {"rule": "incorrect"})

    with pytest.raises(RuntimeError, match="Prompt reflection failed"):
        optimize({"rule": "baseline"}, ["train"], ["val"], evaluate, reflect, budget=8)
