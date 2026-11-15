#!/usr/bin/env python3
"""One offline shadow request per process; run with the pinned eval Python 3.12.

Only --adapter and an absolute --cache are accepted. No application imports, DB,
downloads, cloud fallback, warm serving, or screening calibration are involved.
The parent owns concurrency, timeout/cancellation, and terminating this process.
"""

import argparse
import importlib.metadata
import json
import math
import os
import re
import socket
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
LABELS = ("promotional", "urgent", "needs_reply", "informational")
MAX_REQUEST_BYTES = 65_536
LIMITS = {"subject": 512, "sender": 320, "body": 2000}
FIELDS = {*LIMITS, "language", "body_truncated"}
# These are the S1 artifact pins, not mutable Hub refs or user-supplied paths.
PINS = {
    "laya": ("convaiinnovations/laya", "85cc74ddae6109077ebe2853a9b3077fb6606a78"),
    "strands": (
        "StrandsAgents/strands-decider-2B-qwen3.5-v1-2610",
        "216d1ccb46a9e9b036eb9187b248db98480f77d4",
    ),
    "gliner": ("fastino/GLiNER2.5-Decide", "9d1bfb848cd16d93ee56ccbc59cd92bf0f284d90"),
    "strands-base": ("Qwen/Qwen3.5-2B-Base", "b1485b2fa6dfa1287294f269f5fb618e03d52d7c"),
}
SEMANTICS = {
    "laya": "native_temperature_scaled_binary_option_probability_unvalidated_for_email",
    "strands": "native_kind_temperature_scaled_binary_option_probability_unvalidated_for_email",
    "gliner": "binary_head_softmax_from_raw_logits_temperature_1_unvalidated_for_email",
}
RUNTIME = {
    "torch": "2.15.0",
    "transformers": "5.23.0",
    "peft": "0.21.3",
    "huggingface-hub": "2.4.0",
    "strands-decider": "0.3.0",
    "laya": "0.4.32",
    "gliner2": "2.1.0",
    "psutil": "7.2.2",
}


class BridgeIssue(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code


def response(adapter, status, code=None, scores=None):
    result = {
        "status": status,
        "semantics": SEMANTICS.get(adapter, "unavailable"),
        "revision": PINS[adapter][1] if adapter in SEMANTICS else "unavailable",
    }
    if code:
        result["code"] = code
    if status == "ok":
        result["scores"] = scores
    return result


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's normal error/help may echo arbitrary argv and paths.
        raise BridgeIssue("error", "invalid_arguments")


def parse_arguments(argv):
    parser = Parser(add_help=False, allow_abbrev=False)
    parser.add_argument("--adapter", choices=tuple(SEMANTICS), required=True)
    parser.add_argument("--cache", type=Path, required=True)
    args = parser.parse_args(argv)
    if not args.cache.is_absolute() or len(argv) != 4:
        raise BridgeIssue("error", "invalid_arguments")
    return args


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def read_request(stream):
    raw = stream.read(MAX_REQUEST_BYTES + 1)
    if len(raw) > MAX_REQUEST_BYTES:
        raise BridgeIssue("error", "request_too_large")
    try:
        row = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
        if not isinstance(row, dict) or set(row) != FIELDS:
            raise ValueError("invalid fields")
        if any(type(row[key]) is not str for key in (*LIMITS, "language")):
            raise ValueError("invalid strings")
        if type(row["body_truncated"]) is not bool:
            raise ValueError("invalid truncation")
        # Reject JSON escaped lone surrogates before model/tokenizer code sees them.
        for key in (*LIMITS, "language"):
            row[key].encode("utf-8", errors="strict")
        if not re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", row["language"]):
            raise ValueError("invalid language tag")
        if len(row["language"]) > 35:
            raise ValueError("invalid language tag")
    except (ValueError, TypeError, RecursionError):
        raise BridgeIssue("error", "invalid_request") from None
    return row


def check_coverage(row):
    if row["body_truncated"] or not row["body"].strip():
        raise BridgeIssue("unknown", "incomplete_evidence")
    if any(len(row[key]) > limit for key, limit in LIMITS.items()):
        raise BridgeIssue("unknown", "evidence_too_large")
    # Explicit English only is the supported bridge coverage for this experiment.
    # In particular, und must not silently become English (including for Strands).
    if row["language"] != "en":
        raise BridgeIssue("unknown", "unsupported_language")


def check_runtime():
    if sys.version_info[:2] != (3, 12):
        raise BridgeIssue("unavailable", "python_runtime_mismatch")
    try:
        if any(importlib.metadata.version(name) != version for name, version in RUNTIME.items()):
            raise BridgeIssue("unavailable", "runtime_version_mismatch")
    except importlib.metadata.PackageNotFoundError:
        raise BridgeIssue("unavailable", "runtime_missing") from None


def check_artifacts(adapter, cache):
    """Require complete, exact-sized S1 snapshot files; never use Hub main.

    Artifact sizes catch absent/partial local weights. They are not a substitute
    for the recorded provisioning hashes or an integrity audit of operator files.
    """
    try:
        manifest = json.loads((ROOT / "evidence/upstream-models.json").read_text())
        names = (adapter, "strands-base") if adapter == "strands" else (adapter,)
        paths = {}
        for name in names:
            repo, revision = PINS[name]
            entry = manifest[repo]
            if entry["revision"] != revision:
                raise BridgeIssue("unavailable", "checkpoint_pin_mismatch")
            path = cache / ("models--" + repo.replace("/", "--")) / "snapshots" / revision
            paths[name] = path
            for item in entry["files"]:
                filename = item["name"]
                if filename.startswith(("assets/", "eval/", "training/")):
                    continue
                if name == "laya" and filename.startswith(("multilingual/", "typed-decisions/")):
                    continue
                if (
                    filename.endswith((".json", ".safetensors", ".txt", ".jinja"))
                    and (path / filename).stat().st_size != item["bytes"]
                ):
                    raise BridgeIssue("unavailable", "checkpoint_incomplete")
        if adapter == "strands":
            path = paths[adapter]
            config = json.loads((path / "strands_decider_config.json").read_text())
            provenance = json.loads((path / "provenance.json").read_text())
            repo, revision = PINS["strands-base"]
            # The pinned Strands loader uses config.base_revision, else provenance.
            base_revision = config.get("base_revision") or provenance.get("base_model_revision")
            if (
                config["base_model"] != repo
                or provenance["base_model"] != repo
                or base_revision != revision
            ):
                raise BridgeIssue("unavailable", "checkpoint_pin_mismatch")
    except OSError:
        raise BridgeIssue("unavailable", "checkpoint_missing") from None
    except (ValueError, KeyError, TypeError):
        raise BridgeIssue("unavailable", "checkpoint_metadata_invalid") from None


def load_model(adapter, cache):
    # Script execution already supplies this directory; explicit insertion also
    # supports importlib-based callers and execution from an arbitrary cwd.
    sys.path.insert(0, str(ROOT))
    from adapters import load_adapter, offline_environment

    offline_environment(cache)
    os.environ.update(HF_HUB_DISABLE_IMPLICIT_TOKEN="1", OPENBLAS_NUM_THREADS="2")

    def deny_network(*args, **kwargs):
        raise OSError("offline_bridge")

    # No HTTP endpoint (including loopback), cloud provider, or download is used.
    socket.socket.connect = deny_network
    socket.socket.connect_ex = deny_network
    return load_adapter(
        adapter,
        SimpleNamespace(
            cache=cache,
            device="cpu",
            threads=2,
            style="choice" if adapter == "laya" else "noul",
            reverse_options=False,
        ),
    )


def predict(adapter, cache, row):
    check_coverage(row)
    check_runtime()
    check_artifacts(adapter, cache)
    try:
        model = load_model(adapter, cache)
    except ImportError:
        raise BridgeIssue("unavailable", "runtime_missing") from None
    except Exception:
        raise BridgeIssue("unavailable", "model_load_failed") from None
    try:
        text = f"From: {row['sender']}\nSubject: {row['subject']}\n\n{row['body']}"
        prediction = model.predict(row, text)
        if prediction.status == "unknown":
            return response(adapter, "unknown", "native_context_incomplete")
        if prediction.status in ("error", "unavailable"):
            return response(adapter, prediction.status, "inference_failed")
        scores = prediction.scores
        if (
            prediction.status != "ok"
            or prediction.semantics != SEMANTICS[adapter]
            or not isinstance(scores, dict)
            or set(scores) != set(LABELS)
            or any(
                type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 1
                for score in scores.values()
            )
        ):
            return response(adapter, "error", "invalid_prediction")
        return response(adapter, "ok", scores={key: float(scores[key]) for key in LABELS})
    except Exception:
        raise BridgeIssue("error", "inference_failed") from None


def run(argv, stream):
    adapter = None
    try:
        args = parse_arguments(argv)
        adapter = args.adapter
        return predict(adapter, args.cache, read_request(stream))
    except BridgeIssue as issue:
        return response(adapter, issue.status, issue.code)
    except Exception:
        # Never serialize exception text, source text, paths, args, or native data.
        return response(adapter, "error", "bridge_failed")


def main():
    # Keep only a private protocol descriptor. Silence both Python and native
    # writes for the rest of this one-shot process, including library atexit code.
    protocol_fd = os.dup(1)
    with open(os.devnull, "w") as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
        sys.stdout = sys.stderr = sink
        result = run(sys.argv[1:], sys.stdin.buffer)
        payload = json.dumps(result, allow_nan=False, separators=(",", ":")).encode() + b"\n"
        os.write(protocol_fd, payload)
        os.close(protocol_fd)
        # Leave Python streams usable and silent during interpreter shutdown.
        sys.stdout = sys.stderr = open(os.devnull, "w")  # noqa: SIM115 - process lifetime


if __name__ == "__main__":
    main()
