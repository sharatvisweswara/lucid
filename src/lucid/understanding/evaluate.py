"""Classify and extract against source evidence, never generated summaries."""

import time

from lucid.activity.recording import mark_stage_failed, observe, stage
from lucid.config import settings
from lucid.understanding.class_rules import validate_rows
from lucid.understanding.evidence import SourceEnvelope, fingerprint
from lucid.understanding.registry import definitions
from lucid.understanding.runtime import LocalRuntime, RuntimeFailure
from lucid.understanding.validation import annotate, objects, probabilities, strict_json


def windows(text: str, budget: int, overlap: int = 256):
    """Exact character offsets and complete UTF-8 coverage within a byte budget."""
    if budget < 512 or overlap < 0:
        raise ValueError("invalid_window_budget")
    start = 0
    while start < len(text):
        end = start + min(budget, len(text) - start)
        while len(text[start:end].encode()) > budget:
            end = start + max(1, (end - start) // 2)
        yield {"start": start, "end": end, "text": text[start:end]}
        if end == len(text):
            break
        start = max(start + 1, end - overlap)


def _merge(items: list[dict], spec) -> list[dict]:
    """Only exact complete scoped identity can merge parents across windows."""
    result = []
    for item in items:
        existing = None
        identity = tuple(item[key] for key in spec.identity)
        if all(identity):
            existing = next(
                (
                    row
                    for row in result
                    if tuple(row[key] for key in spec.identity) == identity
                    and all(
                        row[key] == item[key] or row[key] is None or item[key] is None
                        for key in spec.fields
                    )
                ),
                None,
            )
        if existing is None:
            result.append(item)
            continue
        for key in spec.fields:
            if existing[key] is None:
                existing[key] = item[key]
        if spec.children:
            known = {fingerprint(child) for child in existing[spec.children]}
            for child in item[spec.children]:
                if fingerprint(child) not in known:
                    existing[spec.children].append(child)
                    known.add(fingerprint(child))
    return result


def combine_assertions(
    source: list[dict], candidates: list[dict], spec, envelope: SourceEnvelope
) -> list[dict]:
    """Provider fields keep their provenance; matching text adds, never overwrites."""
    remaining = list(candidates)
    combined = []
    for original in source:
        value = {**original}
        if spec.children:
            value[spec.children] = list(original[spec.children])
        conflicts = {}
        identity = tuple(value[key] for key in spec.identity)
        matches = [
            item
            for item in remaining
            if all(identity) and tuple(item[key] for key in spec.identity) == identity
        ]
        for item in matches:
            remaining.remove(item)
            for key in spec.fields:
                if value[key] is None:
                    value[key] = item[key]
                elif item[key] is not None and value[key] != item[key]:
                    conflicts[key] = {"provider": original[key], "model": item[key]}
            if spec.children:
                known = {fingerprint(child) for child in value[spec.children]}
                for child in item[spec.children]:
                    if fingerprint(child) not in known:
                        value[spec.children].append(child)
                        known.add(fingerprint(child))
            if value.get("evidence") is None:
                value["evidence"] = item.get("evidence")
        row = annotate([value], spec, envelope)[0]
        for key in spec.fields:
            if original[key] is not None:
                row["support"][key] = sorted(
                    row["support"].get(key, []),
                    key=lambda anchor: not anchor["pointer"].startswith("/structured/"),
                )
        row.update(origin="provider_and_model" if matches else "provider", conflicts=conflicts)
        row["provider_fields"] = [key for key in spec.fields if original[key] is not None]
        combined.append(row)
    return validate_rows(combined + annotate(remaining, spec, envelope), spec, envelope)


async def evaluate(
    envelope: SourceEnvelope,
    runtime: LocalRuntime,
    on_progress=None,
    *,
    routing_overrides=None,
    only_classes=None,
) -> dict:
    registry = definitions()
    specs = list(registry.values())
    from lucid.understanding.views import model_view

    state = model_view(envelope.analysis_text).text
    report = {
        "version": 1,
        "status": "running",
        "evidence_generation": envelope.generation,
        "classifier": {
            "model": settings.understanding_classifier_model,
            "context": settings.understanding_classifier_context,
        },
        "extractor": {"model": settings.understanding_extractor_model},
        "classification": {"status": "running", "windows": [], "labels": {}},
        "extraction": {},
        "coverage": envelope.coverage,
    }
    scores = {spec.id: [] for spec in specs}
    class_complete = {spec.id: True for spec in specs}
    complete = True
    # Native context errors are explicit. No silent token clipping is accepted.
    async with stage("classify"):
        try:
            report["classifier"]["metadata"] = await runtime.check_classifier()
            if model := (report["classifier"]["metadata"] or {}).get("model"):
                report["classifier"]["model"] = model
            for index, window in enumerate(
                windows(state, 3 * settings.understanding_classifier_context)
            ):
                if index >= settings.understanding_max_windows:
                    report["classification"]["code"] = "source_window_limit"
                    complete = False
                    class_complete = {key: False for key in registry}
                    break
                started = time.monotonic()
                entry = {
                    "start": window["start"],
                    "end": window["end"],
                    "input_sha256": fingerprint(window["text"]),
                }
                try:
                    raw = await runtime.classify(window["text"], specs)
                    values = {}
                    for spec in specs:
                        try:
                            value = probabilities(
                                {"answers": {spec.id: raw["answers"].get(spec.id)}}, [spec.id]
                            )[spec.id]
                            scores[spec.id].append(value)
                            values[spec.id] = value
                        except (ValueError, KeyError, TypeError):
                            complete = False
                            class_complete[spec.id] = False
                            mark_stage_failed()
                    entry.update(
                        status="succeeded" if len(values) == len(specs) else "partial",
                        probabilities=values,
                        raw=raw,
                    )
                except (RuntimeFailure, ValueError, TypeError):
                    complete = False
                    class_complete = {key: False for key in registry}
                    mark_stage_failed()
                    entry.update(status="failed", code="classification_window_failed")
                entry["duration_ms"] = round((time.monotonic() - started) * 1000)
                report["classification"]["windows"].append(entry)
                if on_progress:
                    await on_progress(report)
        except (RuntimeFailure, ValueError, TypeError) as exc:
            complete = False
            class_complete = {key: False for key in registry}
            mark_stage_failed()
            report["classification"]["code"] = (
                str(exc) if isinstance(exc, RuntimeFailure) else "invalid_classifier"
            )
    selected = []
    for spec in specs:
        score = max(scores[spec.id]) if scores[spec.id] else None
        declared = spec.id in envelope.declared_classes
        provisional = (report["classifier"].get("metadata") or {}).get(
            "calibration"
        ) == "provisional_0.5"
        cutoff = 0.5 if provisional else spec.cutoff
        chosen = declared or (score is not None and score >= cutoff)
        report["classification"]["labels"][spec.id] = {
            "probability": score,
            "cutoff": cutoff,
            **({"calibration": "provisional_0.5"} if provisional else {}),
            "declared": declared,
            "decision": "selected"
            if chosen
            else "absent"
            if class_complete[spec.id]
            else "unknown",
            "coverage_complete": class_complete[spec.id],
            "aggregation": "window_max_uncalibrated" if len(scores[spec.id]) > 1 else "native",
        }
        routed = (routing_overrides or {}).get(spec.id, chosen)
        if routed:
            selected.append(spec)
    report["classification"]["status"] = (
        "succeeded" if complete else "partial" if any(scores.values()) else "failed"
    )
    observe("classes", len(selected))
    report["selected_classes"] = [spec.id for spec in selected]
    if hasattr(runtime, "apply_finance_policy"):
        await runtime.apply_finance_policy(report, envelope)
    if routing_overrides:
        report["routing_overrides"] = {"origin": "user", "classes": routing_overrides}
    report["extraction"] = {
        spec.id: {
            "status": "pending",
            "empty": False,
            "objects": [],
            "source_objects": [],
            "windows": [],
        }
        for spec in selected
        if spec.extractable and (only_classes is None or spec.id in only_classes)
    }
    if on_progress:
        await on_progress(report)

    for spec in selected:
        if not spec.extractable or (only_classes is not None and spec.id not in only_classes):
            continue
        result = {
            "status": "running",
            "windows": [],
            "objects": [],
            "class_revision": spec.revision,
        }
        candidates = []
        extraction_complete = True
        async with stage("extract"):
            for index, window in enumerate(windows(state, 20000)):
                if index >= settings.understanding_max_windows:
                    result["code"] = "source_window_limit"
                    extraction_complete = False
                    break
                entry = {"start": window["start"], "end": window["end"]}
                try:
                    raw = await runtime.extract(window["text"], spec)
                    entry["raw"] = raw
                    values = objects(strict_json(raw["message"]["content"]), spec)
                    candidates.extend(values)
                    entry.update(status="succeeded", count=len(values))
                except (RuntimeFailure, ValueError, KeyError, TypeError) as exc:
                    extraction_complete = False
                    mark_stage_failed()
                    entry.update(
                        status="failed",
                        code=str(exc) if isinstance(exc, RuntimeFailure) else "invalid_extraction",
                    )
                result["windows"].append(entry)
        try:
            source_objects = objects({spec.id: envelope.assertions.get(spec.id, [])}, spec)
        except ValueError:
            source_objects = []
            extraction_complete = False
            result["source_code"] = "invalid_source_assertion"
        result["source_objects"] = annotate(source_objects, spec, envelope)
        for item in result["source_objects"]:
            item["origin"] = "provider"
        result["objects"] = combine_assertions(
            source_objects, _merge(candidates, spec), spec, envelope
        )
        result["rejected_objects"] = [
            row for row in result["objects"] if row.get("rejection_code")
        ]
        result["objects"] = [row for row in result["objects"] if not row.get("rejection_code")]
        result["status"] = (
            "succeeded" if extraction_complete else "partial" if candidates else "failed"
        )
        result["empty"] = extraction_complete and not result["objects"]
        report["extraction"][spec.id] = result
        observe("objects", len(result["objects"]))
        if on_progress:
            await on_progress(report)
    report["selected_classes"] = [spec.id for spec in selected]
    report["status"] = (
        "succeeded"
        if complete
        and all(item["status"] == "succeeded" for item in report["extraction"].values())
        else "partial"
    )
    return report
