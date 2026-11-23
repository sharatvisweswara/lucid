"""Shadow-only local decision ensemble, intentionally independent of persistence.

Limits count characters before serialization; Unicode serialization is bounded by
those character limits. Truncated input is never interpreted as complete evidence.
English and unspecified language are the initial supported rubric scope. Every
successful adapter response must contain all four scores: partial label outputs
are not supported by protocol v1. Exactly neutral scores are per-label abstentions.
"""

import asyncio
import math
import threading
import time

from hermione.decisions import adapters
from hermione.decisions.contract import (
    LABELS,
    MAX_BODY_CHARS,
    MAX_MODEL_SECONDS,
    MAX_SENDER_CHARS,
    MAX_SUBJECT_CHARS,
    MAX_TOTAL_SECONDS,
    RUBRIC_VERSION,
    ProtocolError,
    _parse_configs,
    validate_deciders,
)

__all__ = ["evaluate_shadow", "validate_deciders"]
_ACTIVE = threading.Lock()  # Process-wide, including callers in different event loops.


def _nonvote(decider, code, duration=0.0):
    return {
        **decider.public(),
        "status": (
            "unknown"
            if code in {"incomplete_evidence", "missing_evidence", "unsupported_language"}
            else (
                "unavailable" if code in {"busy", "budget_exhausted", "unavailable"} else "error"
            )
        ),
        "code": code,
        "duration_seconds": round(duration, 6),
        "scores": {},
    }


def _aggregate(results):
    labels = {}
    for label in LABELS:
        yes = no = abstain = failure = 0
        participating = []
        for result in results:
            if result["status"] == "unknown":
                abstain += 1
                continue
            if result["status"] != "ok":
                failure += 1
                continue
            score = result["scores"][label]
            if score == 0.5:
                abstain += 1
            else:
                participating.append(result["id"])
                yes += score > 0.5
                no += score < 0.5
        valid = yes + no
        value = yes > no if valid and yes != no else None
        decision = (
            ("yes" if value else "no") if value is not None else ("tie" if valid else "unknown")
        )
        labels[label] = {
            "decision": decision,
            "value": value,
            "yes": yes,
            "no": no,
            "abstain": abstain,
            "failure": failure,
            "configured": len(results),
            "participating": valid,
            "participating_ids": participating,
            "degraded": valid < len(results),
            "agreement": max(yes, no) / valid if valid else None,
        }
    return labels


def _report(configs, results, coverage, status, started):
    labels = _aggregate(results)
    participating = [
        r["id"]
        for r in results
        if r["status"] == "ok" and any(v != 0.5 for v in r["scores"].values())
    ]
    return {
        "version": 1,
        "rubric_version": RUBRIC_VERSION,
        "status": status,
        "coverage": coverage,
        "configured_ids": [d.id for d in configs],
        "participating_ids": participating,
        "degraded": any(label["degraded"] for label in labels.values()),
        "duration_seconds": round(time.monotonic() - started, 6),
        "deciders": results,
        "labels": labels,
        "agreement_meaning": "fraction of valid yes/no votes on the majority side; not confidence",
    }


async def evaluate_shadow(
    *,
    subject,
    sender,
    body,
    deciders: list[dict],
    timeout_seconds: float,
    language="und",
    body_truncated=False,
) -> dict:
    """Return a JSON-safe v1 report; cancellation propagates after child cleanup.

    A nonblocking process-wide slot skips overlapping evaluations rather than
    queueing them. Overall budget is capped at 120s, each decider at 30s, with
    100ms of the overall budget reserved for OS cleanup. Cleanup kills the owned
    process group and reaps its leader even on a successful command invocation.
    """
    started = time.monotonic()
    configs = _parse_configs(deciders)
    if (
        type(timeout_seconds) not in (int, float)
        or not math.isfinite(timeout_seconds)
        or timeout_seconds <= 0
    ):
        raise ValueError("Invalid shadow timeout")
    if not all(isinstance(v, str) for v in (subject, sender, body, language)):
        raise ValueError("Invalid shadow input")
    if type(body_truncated) is not bool:
        raise ValueError("Invalid shadow coverage")
    coverage = {
        "subject_chars_total": len(subject),
        "subject_chars_sent": 0,
        "sender_chars_total": len(sender),
        "sender_chars_sent": 0,
        "body_chars_total": len(body),
        "body_chars_sent": 0,
        "body_truncated": body_truncated or len(body) > MAX_BODY_CHARS,
        "headers_truncated": len(subject) > MAX_SUBJECT_CHARS or len(sender) > MAX_SENDER_CHARS,
        "complete": False,
        "meaning": "bounded source input supplied to adapter; native context coverage is separate",
        "language": language if language in ("en", "und") else "unsupported",
        "limits": {
            "subject_chars": MAX_SUBJECT_CHARS,
            "sender_chars": MAX_SENDER_CHARS,
            "body_chars": MAX_BODY_CHARS,
        },
    }

    def skipped(code):
        return _report(configs, [_nonvote(d, code) for d in configs], coverage, code, started)

    if not configs:
        return skipped("no_deciders")
    if coverage["body_truncated"] or coverage["headers_truncated"]:
        return skipped("incomplete_evidence")
    if not body.strip():
        return skipped("missing_evidence")
    if language not in ("en", "und"):
        return skipped("unsupported_language")
    if not _ACTIVE.acquire(blocking=False):
        return skipped("busy")
    try:
        payload = {
            "subject": subject,
            "sender": sender,
            "body": body,
            "language": language,
            "body_truncated": False,
        }
        results = []
        deadline = started + min(float(timeout_seconds), MAX_TOTAL_SECONDS)
        for decider in configs:
            remaining = deadline - time.monotonic() - 0.1
            if remaining <= 0:
                results.append(_nonvote(decider, "budget_exhausted"))
                continue
            coverage.update(
                subject_chars_sent=len(subject),
                sender_chars_sent=len(sender),
                body_chars_sent=len(body),
                complete=True,
            )
            run_started = time.monotonic()
            try:
                async with asyncio.timeout(min(MAX_MODEL_SECONDS, remaining)):
                    run = adapters.command if decider.kind == "command" else adapters.ollama
                    from hermione.understanding.admission import model_slot

                    async with model_slot():
                        result = await run(decider, payload)
                result = {
                    **decider.public(),
                    **result,
                    "duration_seconds": round(time.monotonic() - run_started, 6),
                }
            except TimeoutError:
                result = _nonvote(decider, "timeout", time.monotonic() - run_started)
            except adapters.OutputLimit:
                result = _nonvote(decider, "output_limit", time.monotonic() - run_started)
            except ProtocolError:
                result = _nonvote(decider, "malformed_response", time.monotonic() - run_started)
            except Exception:
                # No raw exception string, argv, output, source body or endpoint is retained.
                result = _nonvote(decider, "unavailable", time.monotonic() - run_started)
            results.append(result)
        status = "ok" if any(r["status"] == "ok" for r in results) else "unknown"
        return _report(configs, results, coverage, status, started)
    finally:
        _ACTIVE.release()
