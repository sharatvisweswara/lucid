"""Offline wire contracts for providers' dedicated binary-decision APIs."""

from contextlib import suppress

from lucid.understanding.validation import probabilities


def decision_request(provider, model, state, specs):
    if provider == "openai":
        return "/v1/decisions", {
            "model": model,
            "input": state,
            "questions": [
                {"type": "predicate", "name": spec.id, "instructions": spec.definition}
                for spec in specs
            ],
        }
    if provider == "openrouter":
        return "/api/alpha/decisions", {
            "model": model,
            "state": state,
            "questions": {
                spec.id: {"type": "noul", "instructions": spec.definition} for spec in specs
            },
        }
    raise ValueError("unsupported_decision_provider")


def decision_probabilities(provider, response, specs):
    """Refused or malformed probabilities are never interpreted as negative evidence."""
    names = {s.id for s in specs}
    raw = response.get("answers")
    if provider == "openai":
        if not isinstance(raw, list) or len(raw) != len(names):
            raise ValueError("invalid_decision_response")
        values = {
            v["name"]: v for v in raw if isinstance(v, dict) and isinstance(v.get("name"), str)
        }
        kind, field = "predicate", "probability"
    elif provider == "openrouter":
        values = raw
        kind, field = "noul", "noul"
    else:
        raise ValueError("unsupported_decision_provider")
    if not isinstance(values, dict) or set(values) != names:
        raise ValueError("invalid_decision_response")
    result = {}
    for name, answer in values.items():
        result[name] = None
        if isinstance(answer, dict) and answer.get("type") == kind:
            with suppress(ValueError):
                result[name] = probabilities(
                    {"answers": {name: {"noul": answer.get(field)}}}, [name]
                )[name]
    return result
