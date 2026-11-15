"""Four independent questions shared in meaning with S1's screen-v1 rubric."""

import math
import os
import re
import shutil
from dataclasses import asdict, dataclass
from urllib.parse import urlsplit

LABELS = ("promotional", "urgent", "needs_reply", "informational")
RUBRIC_VERSION = "screen-v1"
QUESTIONS = {
    "promotional": (
        "Does this email contain marketing, sales, newsletters, cold outreach, or advertisements?"
    ),
    "urgent": (
        "Does the recipient need to address a real current time-sensitive issue immediately? "
        "A sales deadline alone is not urgent."
    ),
    "needs_reply": (
        "Does this email currently expect a response from the recipient? "
        "Quoted or withdrawn requests do not count."
    ),
    "informational": (
        "Does this email provide status updates, notifications, or factual information "
        "for the recipient?"
    ),
}
SEMANTICS = frozenset(
    {
        "native_temperature_scaled_binary_option_probability_unvalidated_for_email",
        "native_kind_temperature_scaled_binary_option_probability_unvalidated_for_email",
        "binary_head_softmax_from_raw_logits_temperature_1_unvalidated_for_email",
        "generative_self_reported_bounded_scores_not_calibrated_probability",
        "deterministic_binary_indicator_not_probability",
        "deterministic_constant_not_probability",
    }
)
OLLAMA_SEMANTICS = "generative_self_reported_bounded_scores_not_calibrated_probability"
MAX_DECIDERS = 16
MAX_SUBJECT_CHARS = 512
MAX_SENDER_CHARS = 320
MAX_BODY_CHARS = 2000
MAX_OUTPUT_BYTES = 65536
MAX_STDERR_BYTES = 16384
MAX_MODEL_SECONDS = 30.0
MAX_TOTAL_SECONDS = 120.0
SAFE_CODES = frozenset(
    {
        "ok",
        "unknown",
        "unavailable",
        "error",
        "runtime_missing",
        "runtime_version_mismatch",
        "python_runtime_mismatch",
        "incomplete_evidence",
        "evidence_too_large",
        "unsupported_language",
        "model_load_failed",
        "native_context_incomplete",
        "inference_failed",
        "invalid_prediction",
        "invalid_request",
        "checkpoint_pin_mismatch",
        "checkpoint_incomplete",
        "checkpoint_missing",
        "checkpoint_metadata_invalid",
        "request_too_large",
        "invalid_arguments",
        "bridge_failed",
        "missing_evidence",
    }
)
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./:@+-]{0,159}\Z")


@dataclass(frozen=True)
class Decider:
    id: str
    kind: str
    model: str
    revision: str
    base_url: str | None = None
    command: tuple[str, ...] | None = None

    def public(self):
        return {
            "id": self.id,
            "kind": self.kind,
            "model": self.model,
            "configured_model": self.model,
            "observed_model": None,
            "provenance_verification": "not_observed",
            "configured_revision": self.revision,
            "revision": None,
            "runtime": "ollama_local" if self.kind == "ollama" else "isolated_command_cold",
            "semantics": None,
        }


def _token(value):
    return isinstance(value, str) and _TOKEN.fullmatch(value) is not None


def _parse_configs(configs) -> list[Decider]:
    if not isinstance(configs, list) or len(configs) > MAX_DECIDERS:
        raise ValueError("Invalid shadow decider configuration")
    result, ids, identities = [], set(), set()
    for config in configs:
        if not isinstance(config, dict):
            raise ValueError("Invalid shadow decider configuration")
        if not all(_token(config.get(k)) for k in ("id", "model", "revision")):
            raise ValueError("Invalid shadow decider provenance")
        kind = config.get("kind")
        if kind not in ("ollama", "command"):
            raise ValueError("Invalid shadow decider kind")
        if set(config) - {"id", "kind", "model", "revision", "base_url", "command"}:
            raise ValueError("Invalid shadow decider fields")
        base_url, command = None, None
        if kind == "ollama":
            raw = config.get("base_url")
            try:
                url = urlsplit(raw) if isinstance(raw, str) else None
                if (
                    url is None
                    or url.scheme != "http"
                    or url.hostname
                    not in ("127.0.0.1", "::1", "localhost", "host.docker.internal")
                    or url.username is not None
                    or url.password is not None
                    or url.path not in ("", "/")
                    or url.query
                    or url.fragment
                    or config.get("command") is not None
                ):
                    raise ValueError
                port = url.port or 11434
                host = "127.0.0.1" if url.hostname == "localhost" else url.hostname
                # Loopback aliases are the same identity for duplicate detection.
                identity_host = "loopback" if host in ("127.0.0.1", "::1") else host
                base_url = f"http://{'[' + host + ']' if ':' in host else host}:{port}"
            except (ValueError, TypeError, AttributeError):
                raise ValueError("Invalid local Ollama endpoint") from None
            model_identity = config["model"]
            if ":" not in model_identity.rsplit("/", 1)[-1]:
                model_identity += ":latest"
            identity = (kind, identity_host, port, model_identity)
        else:
            argv = config.get("command")
            if (
                not isinstance(argv, list)
                or not 1 <= len(argv) <= 64
                or any(not isinstance(a, str) or not a or len(a) > 4096 or "\0" in a for a in argv)
                or config.get("base_url") is not None
            ):
                raise ValueError("Invalid shadow command")
            command = tuple(argv)
            # Changing claimed model/revision does not create a second command voter.
            executable = os.path.realpath(shutil.which(command[0]) or command[0])
            identity = (kind, executable, *command[1:])
        if config["id"] in ids or identity in identities:
            raise ValueError("Duplicate shadow decider identity")
        ids.add(config["id"])
        identities.add(identity)
        result.append(
            Decider(config["id"], kind, config["model"], config["revision"], base_url, command)
        )
    return result


def validate_deciders(configs) -> list[dict]:
    """Validate without inference; return normalized JSON configurations.

    Errors contain fixed messages only. Unknown fields are rejected. Caller-supplied
    argv and endpoints are never included in reports or exception messages.
    """
    result = []
    for decider in _parse_configs(configs):
        item = {k: v for k, v in asdict(decider).items() if v is not None}
        if decider.command is not None:
            item["command"] = list(decider.command)
        result.append(item)
    return result


class ProtocolError(Exception):
    """No message: never retain untrusted output in an exception."""


def parse_response(data, decider: Decider):
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("status"), str)
        or data.get("status")
        not in {
            "ok",
            "unknown",
            "unavailable",
            "error",
        }
    ):
        raise ProtocolError
    if (
        not isinstance(data.get("semantics"), str)
        or data["semantics"] not in SEMANTICS
        or data.get("revision") != decider.revision
    ):
        raise ProtocolError
    code = data.get("code", data["status"])
    if not isinstance(code, str) or code not in SAFE_CODES:
        raise ProtocolError
    scores = {}
    if data["status"] == "ok":
        raw = data.get("scores")
        if not isinstance(raw, dict) or set(raw) != set(LABELS):
            raise ProtocolError
        for label in LABELS:
            value = raw[label]
            if type(value) not in (int, float) or not 0 <= value <= 1 or not math.isfinite(value):
                raise ProtocolError
            scores[label] = float(value)
    return {
        "status": data["status"],
        "code": code,
        "provenance_verification": "command_reported_matching_revision",
        "scores": scores,
        "semantics": data["semantics"],
        "revision": data["revision"],
    }
