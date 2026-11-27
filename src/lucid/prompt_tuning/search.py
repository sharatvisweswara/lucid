"""Search named text components against a caller-supplied task and evaluation splits."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Observation:
    score: float
    inputs: str
    output: dict
    feedback: Mapping[str, str]


def optimize[T](
    seed: dict[str, str],
    train: Sequence[T],
    validation: Sequence[T],
    evaluate: Callable[[dict[str, str], T], Observation],
    reflect: Callable,
    *,
    budget: int = 80,
    random_seed: int = 17,
):
    """Return GEPA's result. The evaluator supplies feedback for each named component."""
    from gepa import optimize as search
    from gepa.core.adapter import EvaluationBatch, GEPAAdapter

    if not seed or not train or not validation or budget <= len(validation):
        raise ValueError("Provide seed prompts, both splits, and budget above validation size")

    class Adapter(GEPAAdapter):
        def evaluate(self, batch, candidate, capture_traces=False):
            observations = [evaluate(candidate, item) for item in batch]
            for obs in observations:
                if set(candidate) - obs.feedback.keys():
                    raise ValueError("Expected feedback for every named instruction")
                if not isfinite(obs.score) or not 0 <= obs.score <= 1:
                    raise ValueError("Expected a finite task score in [0, 1]")
            return EvaluationBatch(
                outputs=[obs.output for obs in observations],
                scores=[obs.score for obs in observations],
                trajectories=observations if capture_traces else None,
            )

        def make_reflective_dataset(self, candidate, eval_batch, components_to_update):
            return {
                key: [
                    {
                        "Inputs": obs.inputs,
                        "Generated Outputs": obs.output,
                        "Feedback": obs.feedback[key],
                    }
                    for obs in eval_batch.trajectories
                ]
                for key in components_to_update
            }

    # GEPA 0.0.26 catches proposer exceptions internally, including transport errors.
    reflection_error = None

    def propose(prompt):
        nonlocal reflection_error
        try:
            text = reflect(prompt)
            if not isinstance(text, str) or not text.strip():
                raise ValueError("Reflection model returned empty instructions")
            return text
        except Exception as exc:
            reflection_error = exc
            raise

    result = search(
        seed_candidate=seed,
        trainset=list(train),
        valset=list(validation),
        adapter=Adapter(),
        reflection_lm=propose,
        stop_callbacks=[lambda state: reflection_error is not None],
        max_metric_calls=budget,
        seed=random_seed,
        raise_on_exception=True,
    )
    if reflection_error is not None:
        raise RuntimeError("Prompt reflection failed") from reflection_error
    return result


def local_reflector(model: str, base_url: str):
    """Adapt DSPy's chat LM to GEPA's text-returning reflection callable."""
    import dspy

    lm = dspy.LM(
        f"openai/{model}",
        api_base=base_url,
        api_key="ollama",
        temperature=0.7,
        max_tokens=2048,
        cache=False,
    )

    def reflect(prompt):
        response = lm(prompt=prompt) if isinstance(prompt, str) else lm(messages=prompt)
        return response[0]

    return reflect
