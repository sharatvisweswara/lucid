"""Strict wire validation and source support, independent of provider/model."""

import json
import math
import re
from decimal import Decimal
from itertools import islice

from hermione.understanding.evidence import SourceEnvelope
from hermione.understanding.registry import ClassSpec


def strict_json(text: str):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate_json_key")
            result[key] = value
        return result

    def reject_constant(_value):
        raise ValueError("non_finite_json")

    return json.loads(text, object_pairs_hook=pairs, parse_constant=reject_constant)


def probabilities(data: dict, ids: list[str]) -> dict[str, float]:
    answers = data.get("answers")
    if not isinstance(answers, dict) or set(answers) != set(ids):
        raise ValueError("invalid_classification")
    scores = {}
    for name in ids:
        value = answers[name].get("noul") if isinstance(answers[name], dict) else None
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError("invalid_probability")
        scores[name] = float(value)
    return scores


def _scalars(obj: dict, fields: tuple[str, ...], spec: ClassSpec) -> dict:
    if not set(fields) <= set(obj):
        raise ValueError("missing_fields")
    result = {}
    for name in fields:
        value = obj[name]
        if value is not None and not isinstance(value, str):
            if name not in spec.numeric_fields or type(value) not in (float, int):
                raise ValueError("invalid_field_type")
            if not math.isfinite(value):
                raise ValueError("non_finite_value")
            value = str(Decimal(str(value)))
        if isinstance(value, str) and len(value) > 4000:
            raise ValueError("field_too_large")
        result[name] = value
    return result


def objects(data: dict, spec: ClassSpec) -> list[dict]:
    if not isinstance(data, dict) or set(data) != {spec.id}:
        raise ValueError("invalid_class_keys")
    values = data[spec.id]
    if not isinstance(values, list) or len(values) > 32:
        raise ValueError("invalid_object_list")
    parsed = []
    for obj in values:
        if not isinstance(obj, dict):
            raise ValueError("invalid_object")
        expected = set(spec.fields) | {"evidence"}
        if spec.children:
            expected.add(spec.children)
        if set(obj) - expected:
            raise ValueError("unexpected_fields")
        item = _scalars(obj, spec.fields, spec)
        if spec.children:
            children = obj.get(spec.children)
            if not isinstance(children, list) or len(children) > 64:
                raise ValueError("invalid_children")
            item[spec.children] = []
            for child in children:
                if not isinstance(child, dict) or set(child) - set(spec.child_fields):
                    raise ValueError("invalid_child")
                item[spec.children].append(_scalars(child, spec.child_fields, spec))
        evidence = obj.get("evidence")
        if evidence is not None and (not isinstance(evidence, str) or len(evidence) > 4000):
            raise ValueError("invalid_evidence")
        item["evidence"] = evidence
        parsed.append(item)
    return parsed


def anchors(
    value: str, envelope: SourceEnvelope, quote: str | None = None, *, views=None
) -> list[dict]:
    """Literal support is evidence of occurrence, not proof of entity or role."""
    result = []
    if not value:
        return result
    from hermione.understanding.views import model_view

    for part in envelope.parts:
        visible = views[part.id] if views is not None else set(model_view(part.text).offsets)
        quote_start = part.text.find(quote) if quote else -1
        first = (
            quote_start + quote.find(value)
            if quote_start >= 0 and value in quote
            else part.text.find(value)
        )
        starts = [m.start() for m in islice(re.finditer(re.escape(value), part.text), 64)]
        if first >= 0 and first not in starts:
            starts = [first, *starts[:63]]
        starts.sort(key=lambda start: start != first)
        for start in starts:
            if not all(i in visible for i in range(start, start + len(value))):
                continue
            if (
                value[0].isalnum()
                and start
                and (part.text[start - 1].isalnum() or part.text[start - 1] in "_-")
            ) or (
                value[-1].isalnum()
                and start + len(value) < len(part.text)
                and (
                    part.text[start + len(value)].isalnum()
                    or part.text[start + len(value)] in "_-"
                )
            ):
                continue
            location = next(
                (
                    item
                    for item in envelope.locations
                    if item["part_id"] == part.id
                    and item["start"] <= start
                    and start + len(value) <= item["end"]
                ),
                None,
            )
            result.append(
                {
                    "part_id": part.id,
                    "start": start,
                    "end": start + len(value),
                    "pointer": part.pointer,
                    "pages": location["pages"] if location else [],
                }
            )
    for key, field in envelope.structured.items():
        if isinstance(field, (str, int, float)) and not isinstance(field, bool):
            escaped = key.replace("~", "~0").replace("/", "~1")
            scalar = str(field)
            visible = set(model_view(scalar).offsets)
            for match in islice(re.finditer(re.escape(value), scalar), 64):
                if not all(i in visible for i in range(match.start(), match.end())):
                    continue
                if (
                    value[0].isalnum()
                    and match.start()
                    and (scalar[match.start() - 1].isalnum() or scalar[match.start() - 1] in "_-")
                ) or (
                    value[-1].isalnum()
                    and match.end() < len(scalar)
                    and (scalar[match.end()].isalnum() or scalar[match.end()] in "_-")
                ):
                    continue
                result.append(
                    {
                        "pointer": f"/structured/{escaped}",
                        "start": match.start(),
                        "end": match.end(),
                        "representation": "structured_scalar",
                        "transformation": envelope.coverage.get(
                            "structured_transformations", {}
                        ).get(key, "identity"),
                    }
                )
    return result


def annotate(items: list[dict], spec: ClassSpec, envelope: SourceEnvelope) -> list[dict]:
    from hermione.understanding.views import model_view

    views = {part.id: frozenset(model_view(part.text).offsets) for part in envelope.parts}
    results = []
    for item in items:
        support = {}
        for key in spec.fields:
            value = item[key]
            if value:
                support[key] = anchors(value, envelope, item.get("evidence"), views=views)
        if spec.children:
            for index, child in enumerate(item[spec.children]):
                for key, value in child.items():
                    if value:
                        support[f"{spec.children}/{index}/{key}"] = anchors(
                            value, envelope, item.get("evidence"), views=views
                        )
        quote = item.get("evidence")
        results.append(
            {
                "values": item,
                "origin": "model",
                "trust": "source_claim_unconfirmed",
                "support": support,
                "unsupported_fields": [k for k, v in support.items() if not v],
                "quote_supported": bool(quote and anchors(quote, envelope, views=views)),
                "binding_verified": False,
                "missing_identity": [key for key in spec.identity if not item[key]],
                "field_order": [*spec.fields, *([spec.children] if spec.children else [])],
            }
        )
    return results


def mention_anchors(mention: dict, envelope: SourceEnvelope) -> list[dict]:
    """Translate the validated global source span to the actual part/field for the reader."""
    start, end = mention["source_span"]
    title = f"Source title: {envelope.title}"
    offset = len(title)
    if start < offset:
        return [{"pointer": "/title"}]
    if envelope.structured:
        rendered = json.dumps(envelope.structured, ensure_ascii=False, sort_keys=True)
        fields_start = offset + 2 + len("Source fields:\n")
        cursor = fields_start + 1  # Opening root-object brace.
        for key, value in sorted(envelope.structured.items()):
            value_start = cursor + len(json.dumps(key, ensure_ascii=False)) + 2
            value_end = value_start + len(json.dumps(value, ensure_ascii=False, sort_keys=True))
            if value_start <= start < end <= value_end:
                escaped = key.replace("~", "~0").replace("/", "~1")
                return [{"pointer": f"/structured/{escaped}"}]
            cursor = value_end + 2  # Comma and separating space.
        offset += 2 + len("Source fields:\n") + len(rendered)
    for part in envelope.parts:
        if not part.text:
            continue
        part_start = offset + 2 + len(f"[{part.id}]\n")
        if part_start <= start < end <= part_start + len(part.text):
            local_start, local_end = start - part_start, end - part_start
            location = next(
                (
                    item
                    for item in envelope.locations
                    if item["part_id"] == part.id
                    and item["start"] <= local_start
                    and local_end <= item["end"]
                ),
                None,
            )
            return [
                {
                    "part_id": part.id,
                    "pointer": part.pointer,
                    "start": local_start,
                    "end": local_end,
                    "pages": location["pages"] if location else [],
                }
            ]
        offset = part_start + len(part.text)
    return []
