#!/usr/bin/env python3
"Reproducible local triage screening. Run --help; never connects to a database."

import argparse
import hashlib
import importlib.metadata
import json
import platform
import resource
import signal
import sys
import threading
import time
import traceback
from contextlib import suppress
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from core import (
    LABELS,
    QUESTIONS,
    ROOT,
    RUBRIC_VERSION,
    Prediction,
    current_baseline_source,
    excerpt,
    fit_temperatures,
    label_metrics,
    load_fixtures,
    percentile,
    policy_metrics,
    rule_decision,
    summarize,
)


class MemorySampler:
    def __init__(self):
        self.peak = 0
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.sample, daemon=True)

    def sample(self):
        try:
            import psutil

            process = psutil.Process()
            while not self.stop.wait(0.05):
                self.peak = max(self.peak, process.memory_info().rss)
        except ImportError:
            pass

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join()
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        self.peak = max(self.peak, peak if sys.platform == "darwin" else peak * 1024)


def alarm_handler(*args):
    raise TimeoutError("Bounded local model request timed out")


def write_scores(outputs, metadata, out):
    calibration = fit_temperatures(outputs)
    artifact = {
        "rubric": RUBRIC_VERSION,
        "fixture_sha256": metadata["fixture_sha256"],
        "fit_ids": [r["id"] for r in outputs if r["split"] == "calibration"],
        "temperatures": calibration,
        "method": (
            "fixed temperature grid minimizing binary log loss on calibration only; "
            "native temperatures applied first"
        ),
        "numeric_clipping": (
            "input [1e-7,1-1e-7]; temperature-scaled output [1e-12,1-1e-12] "
            "for finite proper scoring"
        ),
    }
    metadata["metrics_core_sha256"] = hashlib.sha256((ROOT / "core.py").read_bytes()).hexdigest()
    metadata["prediction_file_sha256"] = hashlib.sha256(
        (out / "predictions.jsonl").read_bytes()
    ).hexdigest()
    (out / "calibration.json").write_text(json.dumps(artifact, indent=2) + "\n")
    report = {"metadata": metadata, "summary": summarize(outputs, calibration)}
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def rescore(args):
    for path in args.runs:
        metadata = json.loads((path / "report.json").read_text())["metadata"]
        rows = [json.loads(line) for line in (path / "predictions.jsonl").read_text().splitlines()]
        metadata["metrics_recomputed_at"] = datetime.now(UTC).isoformat()
        write_scores(rows, metadata, path)
        print(path)


def run(args):
    from adapters import load_adapter, offline_environment

    offline_environment(args.cache.resolve())
    rows = load_fixtures(args.fixtures)
    if args.ids:
        rows = [r for r in rows if r["id"] in args.ids]
    if args.limit:
        rows = rows[: args.limit]
    if args.smoke:
        rows = [next(r for r in rows if r["body"].strip())] * 4
    if not rows:
        raise ValueError("No fixtures selected")
    args.out.mkdir(parents=True, exist_ok=True)
    metadata = {
        "started_at": datetime.now(UTC).isoformat(),
        "command": sys.argv,
        "mode": "smoke_repeated_single_example" if args.smoke else "provisional_screening",
        "fixture_sha256": hashlib.sha256(args.fixtures.read_bytes()).hexdigest(),
        "triage_source_sha256": current_baseline_source()[2],
        "rubric": RUBRIC_VERSION,
        "label_order": LABELS,
        "questions": QUESTIONS,
        "adapter": args.adapter,
        "device": args.device,
        "threads": args.threads,
        "style": args.style,
        "reverse_options": args.reverse_options,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "database": "none: stdlib fixture evaluator never opens a database",
        "content_network": (
            "loopback only; HF/transformers offline; downloads are explicit provisioning"
        ),
        "runtime_versions": {},
        "scope": "local Mac screening; deployment server hardware unconfirmed",
        "probability_warning": (
            "bounded/native/self-reported scores require task calibration; none "
            "imply probability of correctness"
        ),
        "concurrent_ingest_chat_impact": (
            "NOT MEASURED; sequential two-thread screening avoids application workloads"
        ),
        "cold_definition": (
            "fresh evaluator process imports/model load + first request, "
            "filesystem cache may be warm; endpoint may already be resident"
        ),
    }
    for name in (
        "torch",
        "transformers",
        "strands-decider",
        "laya",
        "gliner2",
        "huggingface-hub",
        "peft",
    ):
        with suppress(importlib.metadata.PackageNotFoundError):
            metadata["runtime_versions"][name] = importlib.metadata.version(name)
    upstream = json.loads((ROOT / "evidence/upstream-models.json").read_text())
    metadata["checkpoints"] = {repo: info["revision"] for repo, info in upstream.items()}
    signal.signal(signal.SIGALRM, alarm_handler)
    outputs, failure = [], None
    with MemorySampler() as memory:
        start = time.perf_counter()
        signal.setitimer(signal.ITIMER_REAL, args.load_timeout)
        try:
            adapter = load_adapter(args.adapter, args)
        except Exception as error:
            failure = f"{type(error).__name__}: {error}"
            metadata["load_error"] = failure
            metadata["load_traceback"] = traceback.format_exc()
            print(metadata["load_traceback"], file=sys.stderr, flush=True)
            adapter = None
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
        metadata["load_ms"] = (time.perf_counter() - start) * 1000
        if args.adapter == "ollama" and adapter is not None:
            metadata["ollama_model_digest"] = adapter.digest
        with (args.out / "predictions.jsonl").open("w") as stream:
            for index, row in enumerate(rows):
                if time.perf_counter() - start > args.max_seconds:
                    failure = (
                        "Run wall-time budget exceeded; remaining examples explicitly unavailable"
                    )
                    adapter = None
                text, coverage = excerpt(row)
                before = time.perf_counter()
                try:
                    signal.setitimer(signal.ITIMER_REAL, args.request_timeout)
                    if adapter is None:
                        prediction = Prediction("unavailable", error=failure)
                    elif not (row["subject"].strip() or row["body"].strip()):
                        prediction = Prediction(
                            "unknown",
                            error="No meaningful subject/body evidence",
                            native={"legacy_empty_would_return_four_zeros": True},
                        )
                    else:
                        prediction = adapter.predict(row, text).validate()
                    if (
                        coverage["body_truncated"]
                        and args.adapter in ("strands", "laya", "gliner")
                        and prediction.status == "ok"
                    ):
                        prediction.status = "unknown"
                        prediction.error = (
                            "Application excerpt omits body evidence; partial scores "
                            "retained only as diagnostics"
                        )
                except Exception as error:
                    prediction = Prediction(
                        "error",
                        error=f"{type(error).__name__}: {error}",
                        native={"traceback": traceback.format_exc()},
                    )
                    print(f"{row['id']}: {prediction.error}", file=sys.stderr, flush=True)
                finally:
                    signal.setitimer(signal.ITIMER_REAL, 0)
                latency_ms = (time.perf_counter() - before) * 1000
                if args.adapter == "ollama" and prediction.status in ("error", "unavailable"):
                    prediction.native["legacy_failure_would_return_four_zeros"] = True
                output = {
                    **row,
                    "prediction": asdict(prediction),
                    "coverage": coverage,
                    "rule_decision": rule_decision(row),
                    "phase": "first_request" if index == 0 else "warm",
                    "latency_ms": latency_ms,
                }
                outputs.append(output)
                stream.write(json.dumps(output, ensure_ascii=False) + "\n")
                stream.flush()
                if index == 0 or (index + 1) % 8 == 0:
                    print(
                        f"{args.adapter}: {index + 1}/{len(rows)} {prediction.status} "
                        f"{output['latency_ms']:.1f} ms",
                        flush=True,
                    )
                if args.pause_seconds and index + 1 < len(rows):
                    time.sleep(args.pause_seconds)
    metadata["peak_process_rss_bytes"] = memory.peak
    metadata["elapsed_seconds"] = time.perf_counter() - start
    metadata["complete"] = len(outputs) == len(rows) and not failure
    metadata["failures"] = sum(
        r["prediction"]["status"] in ("error", "unavailable") for r in outputs
    )
    report = write_scores(outputs, metadata, args.out)
    print(
        json.dumps(
            {
                "out": str(args.out),
                "load_ms": metadata["load_ms"],
                "peak_rss": memory.peak,
                "held_out_statuses": report["summary"]["status_counts"],
                "overall_statuses": report["summary"]["overall_status_counts"],
                "failures": metadata["failures"],
            }
        ),
        flush=True,
    )
    return 1 if failure or metadata["failures"] else 0


def compare(args):
    "Freeze each candidate operating point using calibration only, then inspect test."
    runs = []
    for path in args.runs:
        report = json.loads((path / "report.json").read_text())
        if report["metadata"]["mode"] != "provisional_screening":
            raise ValueError("Smoke is not evaluation")
        if not report["metadata"]["complete"] or report["metadata"]["failures"]:
            raise ValueError(f"Incomplete or failed run: {path}")
        rows = [json.loads(line) for line in (path / "predictions.jsonl").read_text().splitlines()]
        runs.append((path, report, rows))
    baseline = runs[0]
    startup_reports = [
        json.loads((path / "report.json").read_text()) for path in args.startup_runs
    ]
    fingerprints = {r[1]["metadata"]["fixture_sha256"] for r in runs}
    if len(fingerprints) != 1:
        raise ValueError("Fixture versions differ")
    expected_ids = {r["id"] for r in baseline[2]}
    if any({r["id"] for r in rows} != expected_ids for _, _, rows in runs):
        raise ValueError("Run ID sets differ")
    if not any(r["split"] == "calibration" for r in baseline[2]) or not any(
        r["split"] == "test" for r in baseline[2]
    ):
        raise ValueError("Comparison requires calibration and held-out test")
    baseline_cal = [r for r in baseline[2] if r["split"] == "calibration"]
    target = policy_metrics(baseline_cal)["false_quarantine_rate"]
    if target is None:
        raise ValueError("No useful calibration examples")
    common_scored_ids = set.intersection(
        *[
            {r["id"] for r in rows if r["split"] == "test" and r["prediction"]["status"] == "ok"}
            for _, _, rows in runs
        ]
    )
    result = {
        "decision": (
            "NO-GO for production selection: provisional synthetic labels, no "
            "human review, server/concurrency evidence missing"
        ),
        "baseline": str(baseline[0]),
        "common_scored_test_ids": sorted(common_scored_ids),
        "common_subset_warning": (
            "Conditional diagnostics on every run's successful IDs; unsupported/missing/long "
            "examples remain in full-test coverage and policy denominators"
        ),
        "calibration_false_quarantine_target": target,
        "warning": (
            "Matched calibration rates are descriptive; test rates may differ. "
            "Threshold 1.01 means abstain from model quarantine, not an accepted "
            "operating point."
        ),
        "runs": [],
    }
    for path, report, rows in runs:
        cal = [r for r in rows if r["split"] == "calibration"]
        test = [r for r in rows if r["split"] == "test"]
        temperatures = json.loads((path / "calibration.json").read_text())["temperatures"]
        t = 1.0 if path == baseline[0] else temperatures["promotional"]["temperature"]
        cutoffs = [0.6] if path == baseline[0] else [i / 100 for i in range(1, 101)] + [1.01]
        valid = [
            c for c in cutoffs if policy_metrics(cal, c, t)["false_quarantine_rate"] <= target
        ]
        threshold = min(valid) if valid else None
        key_fields = (
            "adapter",
            "device",
            "style",
            "reverse_options",
            "fixture_sha256",
            "threads",
            "rubric",
            "checkpoints",
            "questions",
        )
        compatible = [
            extra
            for extra in startup_reports
            if extra["metadata"]["complete"]
            and not extra["metadata"]["failures"]
            and all(extra["metadata"][key] == report["metadata"][key] for key in key_fields)
        ]
        startup_samples = [
            value["metadata"]["load_ms"] + value["summary"]["latency_ms"]["first_request"]
            for value in [report, *compatible]
        ]
        result["runs"].append(
            {
                "path": str(path),
                "threshold": threshold,
                "promo_temperature": t,
                "calibration_policy": policy_metrics(cal, threshold, t)
                if threshold is not None
                else None,
                "test_policy": policy_metrics(test, threshold, t)
                if threshold is not None
                else None,
                "held_out_raw": report["summary"]["raw"],
                "held_out_calibrated": report["summary"]["calibrated"],
                "common_scored_test_raw": {
                    label: label_metrics([r for r in test if r["id"] in common_scored_ids], label)
                    for label in LABELS
                },
                "warm_latency_ms": report["summary"]["latency_ms"],
                "fresh_process_startup_ms": {
                    "n": len(startup_samples),
                    "samples": startup_samples,
                    "p50": percentile(startup_samples, 0.5),
                    "p95": percentile(startup_samples, 0.95),
                    "meaning": "process load plus first request; filesystem cache uncontrolled",
                    "endpoint_cold": "NOT measured for Ollama; this is client startup only",
                },
                "peak_process_rss_bytes": report["metadata"]["peak_process_rss_bytes"],
            }
        )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n")
    print(args.out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    run_parser = subs.add_parser("run")
    run_parser.add_argument(
        "--adapter",
        choices=("zeros", "keywords", "ollama", "strands", "laya", "gliner"),
        required=True,
    )
    run_parser.add_argument("--fixtures", type=Path, default=ROOT / "fixtures/screening.jsonl")
    run_parser.add_argument("--out", type=Path, required=True)
    run_parser.add_argument("--cache", type=Path, default=ROOT / ".cache/hub")
    run_parser.add_argument("--device", choices=("cpu", "mps"), default="cpu")
    run_parser.add_argument("--threads", type=int, choices=(1, 2), default=2)
    run_parser.add_argument("--style", choices=("noul", "choice"), default="noul")
    run_parser.add_argument("--reverse-options", action="store_true")
    run_parser.add_argument("--endpoint", default="http://127.0.0.1:11434")
    run_parser.add_argument("--model", default="llama3.2:3b")
    run_parser.add_argument("--expected-digest", help="Require this cached Ollama model digest")
    run_parser.add_argument("--ids", nargs="+")
    run_parser.add_argument("--limit", type=int)
    run_parser.add_argument("--smoke", action="store_true")
    run_parser.add_argument("--request-timeout", type=float, default=30.0)
    run_parser.add_argument("--load-timeout", type=float, default=180.0)
    run_parser.add_argument("--max-seconds", type=float, default=600.0)
    run_parser.add_argument(
        "--pause-seconds",
        type=float,
        default=0.0,
        help="Yield between requests; excluded from request latency",
    )
    compare_parser = subs.add_parser("compare")
    compare_parser.add_argument(
        "--runs",
        type=Path,
        nargs="+",
        required=True,
        help="Baseline first, identical fixture/ID sets",
    )
    compare_parser.add_argument("--out", type=Path, required=True)
    compare_parser.add_argument(
        "--startup-runs",
        type=Path,
        nargs="*",
        default=[],
        help="Additional fresh-process smoke runs for startup percentiles",
    )
    rescore_parser = subs.add_parser("score", help="Recompute metrics from saved real predictions")
    rescore_parser.add_argument("--runs", type=Path, nargs="+", required=True)
    args = parser.parse_args()
    if args.command == "run" and (
        min(args.request_timeout, args.load_timeout, args.max_seconds) <= 0
        or args.pause_seconds < 0
        or (args.limit is not None and args.limit <= 0)
    ):
        parser.error("Timeouts, run budget and limit must be positive; pause must be nonnegative")
    if args.command == "compare":
        compare(args)
        return 0
    if args.command == "score":
        rescore(args)
        return 0
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
