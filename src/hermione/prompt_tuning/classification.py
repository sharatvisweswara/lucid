"""Tune the independent class definitions used by Hermione's understanding runtime."""

import asyncio
from dataclasses import dataclass, replace
from pathlib import Path

from hermione.config import settings
from hermione.prompt_tuning.search import Observation
from hermione.understanding.evaluate import windows
from hermione.understanding.registry import definitions
from hermione.understanding.validation import probabilities, strict_json
from hermione.understanding.views import model_view


@dataclass(frozen=True)
class Case:
    id: str
    text: str
    labels: frozenset[str]


def load_cases(path: Path, classes):
    splits = {name: [] for name in ("train", "validation", "test")}
    ids, texts = set(), set()
    for line_no, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = strict_json(line)
            key, split, text, labels = (row[k] for k in ("id", "split", "text", "labels"))
            if not all(isinstance(v, str) and v.strip() for v in (key, text)):
                raise ValueError("empty id or text")
            normalized = " ".join(text.split()).casefold()
            if key in ids or normalized in texts:
                raise ValueError("duplicate id or source text")
            if not isinstance(labels, list) or len(labels) != len(set(labels)):
                raise ValueError("expected a list of unique labels")
            if set(labels) - set(classes):
                raise ValueError("unknown label")
            splits[split].append(Case(key, text, frozenset(labels)))
            ids.add(key)
            texts.add(normalized)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{path}:{line_no}: {exc}") from exc
    if not all(splits.values()):
        raise ValueError("Each of train, validation and test requires at least one row")
    return splits


class DecisionTask:
    def __init__(self, runtime, runner: asyncio.Runner):
        self.runtime = runtime
        self.runner = runner
        self.classes = definitions()
        self.seed = {key: spec.definition for key, spec in self.classes.items()}

    def evaluate(self, prompts, case):
        specs = [replace(spec, definition=prompts[key]) for key, spec in self.classes.items()]
        scores = self.runner.run(self._scores(case.text, specs))
        predicted = {spec.id for spec in specs if scores[spec.id] >= spec.cutoff}
        feedback = {}
        for spec in specs:
            expected, actual = spec.id in case.labels, spec.id in predicted
            feedback[spec.id] = (
                f"Class {spec.id}: expected {expected}, selected {actual}. "
                f"Native score {scores[spec.id]:.4f}, inclusive cutoff {spec.cutoff}."
            )
        return Observation(
            float(predicted == case.labels),
            case.text,
            {"selected": sorted(predicted), "scores": scores},
            feedback,
        )

    async def _scores(self, text, specs):
        ids = [spec.id for spec in specs]
        scores = {}
        state = model_view(text).text
        for index, window in enumerate(
            windows(state, 3 * settings.understanding_classifier_context)
        ):
            if index >= settings.understanding_max_windows:
                raise ValueError("Example exceeds classifier window limit")
            raw = await self.runtime.classify(window["text"], specs)
            for key, value in probabilities({"answers": raw["answers"]}, ids).items():
                scores[key] = max(value, scores.get(key, 0.0))
        if not scores:
            raise ValueError("Example has no classifiable source")
        return scores


def report(task, prompts, cases):
    rows = []
    counts = {key: dict(tp=0, fp=0, fn=0, tn=0) for key in prompts}
    for case in cases:
        observation = task.evaluate(prompts, case)
        selected = observation.output["selected"]
        for key, tally in counts.items():
            correct = (key in selected) == (key in case.labels)
            tally[("t" if correct else "f") + ("p" if key in selected else "n")] += 1
        rows.append(
            {
                "id": case.id,
                "expected": sorted(case.labels),
                **observation.output,
                "exact": bool(observation.score),
            }
        )
    return {
        "exact_match": sum(row["exact"] for row in rows) / len(rows),
        "per_class": counts,
        "cases": rows,
    }
