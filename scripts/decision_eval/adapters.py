"Local-only screening adapters. No application configuration or provider fallback."

import json
import os
import socket
import urllib.request
from urllib.parse import urlsplit

from core import LABELS, QUESTIONS, ROOT, Prediction, current_baseline_source


def offline_environment(cache):
    os.environ.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        HF_HUB_DISABLE_XET="1",
        USE_TF="0",
        TOKENIZERS_PARALLELISM="false",
        HF_HUB_CACHE=str(cache),
        OMP_NUM_THREADS="2",
        MKL_NUM_THREADS="2",
    )
    original = socket.socket.connect

    def local_connect(sock, address):
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1"):
            raise RuntimeError("Evaluation blocks non-loopback network connections")
        return original(sock, address)

    socket.socket.connect = local_connect


def snapshot(name, cache):
    from provision import REPOS

    entry = json.loads((ROOT / "evidence/upstream-models.json").read_text())[REPOS[name]]
    path = cache / ("models--" + REPOS[name].replace("/", "--")) / "snapshots" / entry["revision"]
    if not path.is_dir():
        raise FileNotFoundError(f"Missing pinned {name} artifacts; run provision.py explicitly")
    return str(path)


def question_schema(style="noul", reverse=False):
    if style == "noul":
        return {k: {"type": "noul", "instructions": question} for k, question in QUESTIONS.items()}
    # A/B keys remain semantically stable when option insertion order is reversed.
    choices = [("A", "yes"), ("B", "no")]
    if reverse:
        choices.reverse()
    return {
        k: {"type": "choice", "instructions": q, "criteria": dict(choices)}
        for k, q in QUESTIONS.items()
    }


class ZeroBaseline:
    "Current failure's four-zero values, intentionally labeled as a diagnostic baseline."

    semantics = "deterministic_constant_not_probability"

    def predict(self, row, text):
        return Prediction("ok", dict.fromkeys(LABELS, 0.0), self.semantics)


class KeywordBaseline:
    semantics = "deterministic_binary_indicator_not_probability"

    def predict(self, row, text):
        text = (row["subject"] + "\n" + row["body"][:2000]).lower()
        terms = {
            "promotional": ("sale", "discount", "subscribe", "offer", "buy ", "newsletter"),
            "urgent": ("immediately", "right now", "within the next hour", "is down", "urgent"),
            "needs_reply": ("reply", "respond", "email feedback", "let me know"),
            "informational": ("fyi", "notification", "update", "report", "receipt", "attached"),
        }
        return Prediction(
            "ok",
            {label: float(any(t in text for t in terms[label])) for label in LABELS},
            self.semantics,
        )


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise RuntimeError("Redirects forbidden for local model endpoint")


class OllamaBaseline:
    semantics = "generative_self_reported_bounded_scores_not_calibrated_probability"

    def __init__(self, endpoint, model, expected_digest=None):
        url = urlsplit(endpoint)
        if (
            url.scheme != "http"
            or url.hostname not in ("127.0.0.1", "::1")
            or url.username
            or url.password
            or url.query
            or url.fragment
        ):
            raise ValueError("Only explicit HTTP loopback Ollama URLs are permitted")
        self.endpoint, self.model = endpoint.rstrip("/"), model
        self.helpers, self.prompt, self.source_sha = current_baseline_source()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with self.opener.open(self.endpoint + "/api/tags", timeout=5) as response:
            inventory = json.load(response)
        found = next((entry for entry in inventory["models"] if entry["name"] == model), None)
        if found is None:
            raise FileNotFoundError(
                "Requested local model is not cached; evaluation never pulls it"
            )
        self.digest = found["digest"]
        if expected_digest and self.digest != expected_digest:
            raise ValueError("Local model digest differs from the explicitly pinned baseline")

    def predict(self, row, text):
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": self.prompt},
                {"role": "user", "content": text},
            ],
            "temperature": 0.0,
            "max_tokens": 64,
            "stream": False,
        }
        request = urllib.request.Request(
            self.endpoint + "/v1/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        with self.opener.open(request, timeout=30) as response:
            data = json.load(response)
        raw = data["choices"][0]["message"].get("content") or ""
        try:
            scores = json.loads(self.helpers["_clean_classifier_json"](raw))
            # Retain the current app's absent-field defaults, recording missing keys.
            parsed = {label: float(scores.get(label, 0.0)) for label in LABELS}
            result = Prediction(
                "ok",
                parsed,
                self.semantics,
                native={
                    "raw": raw,
                    "usage": data.get("usage"),
                    "missing_keys_defaulted_to_zero": [
                        label for label in LABELS if label not in scores
                    ],
                },
            )
            return result.validate()
        except (TypeError, ValueError, KeyError) as error:
            return Prediction(
                "error",
                error=f"{type(error).__name__}: {error}",
                native={"raw": raw, "legacy_failure_would_return_four_zeros": True},
            )


class LayaAdapter:
    semantics = "native_temperature_scaled_binary_option_probability_unvalidated_for_email"

    def __init__(self, cache, device, style, reverse):
        import laya

        self.model = laya.load(
            snapshot("laya", cache), device=device, backend="eager", vegaml=False
        )
        self.questions = question_schema(style, reverse)
        self.style = style

    def predict(self, row, text):
        if row["language"] != "en":
            return Prediction("unknown", error="English checkpoint: unsupported language")
        result = self.model.predict(text, self.questions)
        scores = {
            label: float(
                result["answers"][label]["noul"]
                if self.style == "noul"
                else result["answers"][label]["probabilities"]["A"]
            )
            for label in LABELS
        }
        truncated = result.get("usage", {}).get("truncated", False)
        return Prediction(
            "unknown" if truncated else "ok",
            scores,
            self.semantics,
            "Native context truncated" if truncated else None,
            result,
        )


class StrandsAdapter:
    semantics = "native_kind_temperature_scaled_binary_option_probability_unvalidated_for_email"

    def __init__(self, cache, device, style, reverse):
        from strands_decider.infer import load_engine
        from strands_decider.schema import SystemOneRequest

        self.model = load_engine(snapshot("strands", cache), device=device)
        self.request_class = SystemOneRequest
        self.questions = question_schema(style, reverse)
        self.style = style

    def predict(self, row, text):
        result = self.model.evaluate(
            self.request_class(state=text, questions=self.questions)
        ).model_dump()
        scores = {
            label: float(
                result["answers"][label]["noul"]
                if self.style == "noul"
                else result["answers"][label]["probabilities"]["A"]
            )
            for label in LABELS
        }
        # Check the excerpt against Strands' native window, including question tokens.
        # Verify token fit explicitly; never infer full coverage from a successful call.
        from strands_decider.prompting import render_question, render_state

        state = self.model.tok(render_state(text), add_special_tokens=False)["input_ids"]
        rendered = [
            render_question(q)
            for q in self.request_class(state=text, questions=self.questions).questions.values()
        ]
        question_tokens = [
            len(self.model.tok(q.text, add_special_tokens=False)["input_ids"]) for q in rendered
        ]
        truncated = len(state) + max(question_tokens) > self.model.model.config.max_length
        result["coverage"] = {
            "state_tokens": len(state),
            "largest_question_tokens": max(question_tokens),
            "native_truncated": truncated,
        }
        return Prediction(
            "unknown" if truncated else "ok",
            scores,
            self.semantics,
            "Native context truncated" if truncated else None,
            result,
        )


class GlinerAdapter:
    semantics = "binary_head_softmax_from_raw_logits_temperature_1_unvalidated_for_email"

    def __init__(self, cache, device, style, reverse):
        from gliner2 import AutoExtractor
        from gliner2.classification import ClassificationSchema, Classifier, compile_schema

        self.model = (
            AutoExtractor.from_pretrained(snapshot("gliner", cache), local_files_only=True)
            .to(device)
            .eval()
        )
        schema = ClassificationSchema()
        labels = ["no", "yes"] if reverse else ["yes", "no"]
        for label, q in QUESTIONS.items():
            schema.single(label, labels, instruction=q, activation="softmax")
        self.schema = compile_schema(schema)
        self.classifier = Classifier(self.model, device=device).eval()

    def predict(self, row, text):
        if row["language"] != "en":
            return Prediction("unknown", error="English checkpoint: unsupported language")
        result = self.classifier.score(text, self.schema)
        scores = {label: result.probability(label, "yes") for label in LABELS}
        # The scorer defaults to no word cap, but the underlying encoder may still truncate.
        # Keep conservative budget to reserve schema tokens under its 512-token encoder.
        tokens = len(self.model.processor.tokenizer(text, add_special_tokens=False)["input_ids"])
        native = {
            "logits": {k: dict(v) for k, v in result.tasks.items()},
            "state_tokens": tokens,
            "coverage_note": (
                "inputs over 256 tokens abstain conservatively; schema also consumes "
                "encoder context"
            ),
        }
        return Prediction(
            "unknown" if tokens > 256 else "ok",
            scores,
            self.semantics,
            "Conservative encoder state budget exceeded" if tokens > 256 else None,
            native,
        )


def load_adapter(name, args):
    if name == "zeros":
        return ZeroBaseline()
    if name == "keywords":
        return KeywordBaseline()
    if name == "ollama":
        return OllamaBaseline(args.endpoint, args.model, args.expected_digest)
    import torch

    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    cls = {"strands": StrandsAdapter, "laya": LayaAdapter, "gliner": GlinerAdapter}[name]
    return cls(args.cache, args.device, args.style, args.reverse_options)
