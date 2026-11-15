"""Weight-free stdlib protocol/adapter tests (Python 3.12 and application 3.13)."""

import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adapters
import shadow_bridge as bridge

SECRET = "private-source-marker-74391"
ROW = {
    "subject": "Synthetic update",
    "sender": "robot@example.invalid",
    "body": "FYI: the synthetic test is complete.",
    "language": "en",
    "body_truncated": False,
}
ARGV = ["--adapter", "laya", "--cache", "/nonexistent/offline-cache"]


def request(row=None):
    return io.BytesIO(json.dumps(ROW if row is None else row).encode())


def prediction(adapter="laya", status="ok", scores=None):
    return SimpleNamespace(
        status=status,
        scores=dict.fromkeys(bridge.LABELS, 0.75) if scores is None else scores,
        semantics=bridge.SEMANTICS[adapter],
        native={"raw": SECRET},
        error=SECRET,
    )


class ProtocolTests(unittest.TestCase):
    def test_exact_request_and_bounded_read(self):
        self.assertEqual(bridge.read_request(request()), ROW)
        stream = io.BytesIO(b"x" * (bridge.MAX_REQUEST_BYTES + 10))
        result = bridge.run(ARGV, stream)
        self.assertEqual(result["code"], "request_too_large")
        self.assertEqual(stream.tell(), bridge.MAX_REQUEST_BYTES + 1)

    def test_malformed_data_is_safe_error(self):
        cases = [
            b"",
            b"[]",
            b"null",
            b"\xff",
            b"{" + SECRET.encode(),
            json.dumps(ROW).encode() + b"{}",
            json.dumps(ROW | {"body": 3}).encode(),
            json.dumps(ROW | {"body_truncated": 1}).encode(),
            json.dumps(ROW | {"language": None}).encode(),
            json.dumps(ROW | {"language": "e\n" + SECRET}).encode(),
            json.dumps(ROW | {"body": "\ud800"}).encode(),
            json.dumps(ROW | {"extra": SECRET}).encode(),
            json.dumps({key: value for key, value in ROW.items() if key != "body"}).encode(),
            json.dumps(ROW).encode()[:-1] + b',"body":"duplicate"}',
            b"[" * 1500 + b"]" * 1500,
        ]
        for raw in cases:
            with self.subTest(raw=raw[:30]):
                result = bridge.run(ARGV, io.BytesIO(raw))
                self.assertEqual(result["status"], "error")
                self.assertEqual(result["code"], "invalid_request")
                self.assertNotIn(SECRET, json.dumps(result))
                self.assertNotIn("scores", result)
                self.assertEqual(result["revision"], bridge.PINS["laya"][1])

    def test_coverage_abstains_without_loading_or_runtime(self):
        cases = [
            ({"language": "und"}, "unsupported_language"),
            ({"language": "fr"}, "unsupported_language"),
            ({"language": "en-US"}, "unsupported_language"),
            ({"body_truncated": True}, "incomplete_evidence"),
            ({"body": " \n"}, "incomplete_evidence"),
            *[
                ({key: "x" * (limit + 1)}, "evidence_too_large")
                for key, limit in bridge.LIMITS.items()
            ],
        ]
        for adapter in bridge.SEMANTICS:
            for changes, code in cases:
                with (
                    self.subTest(adapter=adapter, code=code),
                    patch.object(bridge, "check_runtime") as runtime,
                    patch.object(bridge, "load_model") as load,
                ):
                    result = bridge.run(
                        ["--adapter", adapter, "--cache", "/cache"], request(ROW | changes)
                    )
                    self.assertEqual(result["status"], "unknown")
                    self.assertEqual(result["code"], code)
                    self.assertEqual(result["semantics"], bridge.SEMANTICS[adapter])
                    self.assertEqual(result["revision"], bridge.PINS[adapter][1])
                    self.assertNotIn("scores", result)
                    runtime.assert_not_called()
                    load.assert_not_called()

    def test_exact_fixed_arguments(self):
        for argv in [
            [],
            ["--adapter", SECRET],
            ARGV + [SECRET],
            ["--adapter", "laya", "--cache", "relative"],
            ["--adapter", "laya", "--cache", "/cache", "--device", "mps"],
            ["--ad", "laya", "--cache", "/cache"],
            ARGV + ["--adapter", "gliner"],
            ["--help"],
        ]:
            with self.subTest(argv=argv):
                result = bridge.run(argv, request())
                self.assertEqual(result["code"], "invalid_arguments")
                self.assertNotIn(SECRET, json.dumps(result))

    def test_missing_and_mismatched_runtime(self):
        with (
            patch.object(bridge.sys, "version_info", (3, 12)),
            patch.object(
                bridge.importlib.metadata,
                "version",
                side_effect=bridge.importlib.metadata.PackageNotFoundError(SECRET),
            ),
        ):
            self.assertEqual(bridge.run(ARGV, request())["code"], "runtime_missing")
        with (
            patch.object(bridge.sys, "version_info", (3, 12)),
            patch.object(bridge.importlib.metadata, "version", return_value="wrong"),
        ):
            self.assertEqual(bridge.run(ARGV, request())["code"], "runtime_version_mismatch")
        with patch.object(bridge.sys, "version_info", (3, 13)):
            self.assertEqual(bridge.run(ARGV, request())["code"], "python_runtime_mismatch")
        with (
            patch.object(bridge.sys, "version_info", (3, 12)),
            patch.object(
                bridge.importlib.metadata, "version", side_effect=bridge.RUNTIME.__getitem__
            ),
        ):
            bridge.check_runtime()

    def test_prediction_validation_and_sanitized_failures(self):
        cases = [
            (prediction(), "ok", None),
            (prediction(status="unknown"), "unknown", "native_context_incomplete"),
            (prediction(status="unavailable"), "unavailable", "inference_failed"),
            (prediction(status="error"), "error", "inference_failed"),
            (prediction(status="other"), "error", "invalid_prediction"),
            (prediction(scores={"promotional": 0.1}), "error", "invalid_prediction"),
        ]
        for value in [True, None, "0.2", float("nan"), float("inf"), -0.1, 1.1]:
            cases.append(
                (
                    prediction(scores=dict.fromkeys(bridge.LABELS, value)),
                    "error",
                    "invalid_prediction",
                )
            )
        for pred, status, code in cases:
            with (
                self.subTest(status=status, code=code),
                patch.object(bridge, "check_runtime"),
                patch.object(bridge, "check_artifacts"),
                patch.object(
                    bridge,
                    "load_model",
                    return_value=SimpleNamespace(predict=lambda *_, pred=pred: pred),
                ),
            ):
                result = bridge.run(ARGV, request(ROW | {"body": SECRET}))
                self.assertEqual(result["status"], status)
                self.assertEqual(result.get("code"), code)
                self.assertEqual("scores" in result, status == "ok")
                self.assertNotIn(SECRET, json.dumps(result))
        for error, code in [
            (ImportError(SECRET), "runtime_missing"),
            (RuntimeError(SECRET), "model_load_failed"),
        ]:
            with (
                patch.object(bridge, "check_runtime"),
                patch.object(bridge, "check_artifacts"),
                patch.object(bridge, "load_model", side_effect=error),
            ):
                result = bridge.run(ARGV, request())
                self.assertEqual(result["status"], "unavailable")
                self.assertEqual(result["code"], code)
                self.assertNotIn(SECRET, json.dumps(result))
        with (
            patch.object(bridge, "check_runtime"),
            patch.object(bridge, "check_artifacts"),
            patch.object(
                bridge,
                "load_model",
                return_value=SimpleNamespace(predict=Mock(side_effect=RuntimeError(SECRET))),
            ),
        ):
            self.assertEqual(bridge.run(ARGV, request())["code"], "inference_failed")

    def test_real_cli_from_arbitrary_cwd_no_app_dependency(self):
        with tempfile.TemporaryDirectory() as directory:
            process = subprocess.run(
                [sys.executable, str(bridge.ROOT / "shadow_bridge.py"), *ARGV],
                input=json.dumps(ROW | {"language": "und", "body": SECRET}).encode(),
                cwd=directory,
                capture_output=True,
                timeout=10,
            )
        self.assertEqual(process.returncode, 0)
        self.assertEqual(json.loads(process.stdout)["code"], "unsupported_language")
        self.assertEqual(process.stderr, b"")
        self.assertNotIn(SECRET.encode(), process.stdout)

    def test_noisy_libraries_and_shutdown_cannot_pollute_protocol(self):
        # This calls the real one-shot main and proves Python/native stdout/stderr,
        # exceptions and atexit output cannot escape, even when they contain data.
        program = """
import atexit, os, sys
sys.path.insert(0, sys.argv.pop(1))
import shadow_bridge as b
from types import SimpleNamespace
b.check_runtime = lambda: None
b.check_artifacts = lambda *args: None
def noise(*args):
    for fd in (1, 2):
        os.write(fd, b'private-source-marker-74391')
    print('private-source-marker-74391')
    print('private-source-marker-74391', file=sys.stderr)
def load(adapter, cache):
    noise()
    atexit.register(noise)
    def predict(row, text):
        noise()
        assert row['body'] in text
        return SimpleNamespace(status='ok', scores=dict.fromkeys(b.LABELS, 0.5),
                               semantics=b.SEMANTICS[adapter])
    return SimpleNamespace(predict=predict)
b.load_model = load
b.main()
"""
        for adapter in bridge.SEMANTICS:
            process = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    program,
                    str(bridge.ROOT),
                    "--adapter",
                    adapter,
                    "--cache",
                    "/cache",
                ],
                input=json.dumps(ROW | {"body": SECRET}).encode(),
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(process.returncode, 0)
            result = json.loads(process.stdout)
            self.assertEqual(result["status"], "ok")
            self.assertEqual(result["revision"], bridge.PINS[adapter][1])
            self.assertEqual(result["semantics"], bridge.SEMANTICS[adapter])
            self.assertLess(len(process.stdout), 1024)
            self.assertEqual(process.stdout.count(b"\n"), 1)
            self.assertEqual(process.stderr, b"")
            self.assertNotIn(SECRET.encode(), process.stdout)


class ArtifactTests(unittest.TestCase):
    def test_pins_and_selected_laya_representation_match_evidence(self):
        manifest = json.loads((bridge.ROOT / "evidence/upstream-models.json").read_text())
        for repo, revision in bridge.PINS.values():
            self.assertEqual(manifest[repo]["revision"], revision)
        selection = json.loads((bridge.ROOT / "evidence/laya-selection.json").read_text())
        self.assertEqual(selection["chosen_representation"], "choice")
        for name, cls in [
            ("laya", adapters.LayaAdapter),
            ("strands", adapters.StrandsAdapter),
            ("gliner", adapters.GlinerAdapter),
        ]:
            self.assertEqual(bridge.SEMANTICS[name], cls.semantics)

    def test_missing_partial_and_wrong_pin_artifacts_never_load(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "evidence").mkdir()
            repo, revision = bridge.PINS["laya"]
            manifest = {
                repo: {"revision": revision, "files": [{"name": "model.safetensors", "bytes": 3}]}
            }
            manifest_path = root / "evidence/upstream-models.json"
            manifest_path.write_text(json.dumps(manifest))
            cache = root / "hub"
            path = cache / ("models--" + repo.replace("/", "--")) / "snapshots" / revision
            with patch.object(bridge, "ROOT", root):
                with self.assertRaises(bridge.BridgeIssue) as error:
                    bridge.check_artifacts("laya", cache)
                self.assertEqual(error.exception.code, "checkpoint_missing")
                path.mkdir(parents=True)
                (path / "model.safetensors").write_bytes(b"xx")
                with self.assertRaises(bridge.BridgeIssue) as error:
                    bridge.check_artifacts("laya", cache)
                self.assertEqual(error.exception.code, "checkpoint_incomplete")
                (path / "model.safetensors").write_bytes(b"xxx")
                bridge.check_artifacts("laya", cache)
                manifest[repo]["revision"] = "wrong"
                manifest_path.write_text(json.dumps(manifest))
                with self.assertRaises(bridge.BridgeIssue) as error:
                    bridge.check_artifacts("laya", cache)
                self.assertEqual(error.exception.code, "checkpoint_pin_mismatch")

    def test_strands_requires_the_pinned_base_snapshot_and_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "evidence").mkdir()
            cache = root / "hub"
            repo, revision = bridge.PINS["strands"]
            base_repo, base_revision = bridge.PINS["strands-base"]
            path = cache / ("models--" + repo.replace("/", "--")) / "snapshots" / revision
            base_path = (
                cache / ("models--" + base_repo.replace("/", "--")) / "snapshots" / base_revision
            )
            path.mkdir(parents=True)
            config = {"base_model": base_repo}
            provenance = {"base_model": base_repo, "base_model_revision": base_revision}
            (path / "strands_decider_config.json").write_text(json.dumps(config))
            (path / "provenance.json").write_text(json.dumps(provenance))
            manifest = {
                repo: {"revision": revision, "files": []},
                base_repo: {
                    "revision": base_revision,
                    "files": [{"name": "model.safetensors", "bytes": 3}],
                },
            }
            (root / "evidence/upstream-models.json").write_text(json.dumps(manifest))
            with patch.object(bridge, "ROOT", root):
                with self.assertRaises(bridge.BridgeIssue) as error:
                    bridge.check_artifacts("strands", cache)
                self.assertEqual(error.exception.code, "checkpoint_missing")
                base_path.mkdir(parents=True)
                (base_path / "model.safetensors").write_bytes(b"xxx")
                bridge.check_artifacts("strands", cache)
                config["base_revision"] = "mutable-or-other-revision"
                (path / "strands_decider_config.json").write_text(json.dumps(config))
                with self.assertRaises(bridge.BridgeIssue) as error:
                    bridge.check_artifacts("strands", cache)
                self.assertEqual(error.exception.code, "checkpoint_pin_mismatch")


class AdapterTests(unittest.TestCase):
    def test_cpu_choice_and_offline_environment_with_stub_laya_runtime(self):
        torch = SimpleNamespace(set_num_threads=Mock(), set_num_interop_threads=Mock())
        load = Mock(
            return_value=SimpleNamespace(
                predict=lambda *_: {
                    "answers": {
                        label: {"probabilities": {"A": 0.2, "B": 0.8}} for label in bridge.LABELS
                    },
                    "usage": {"truncated": False},
                }
            )
        )
        with (
            patch.dict(sys.modules, {"torch": torch, "laya": SimpleNamespace(load=load)}),
            patch.dict(os.environ),
            patch.object(socket.socket, "connect"),
            patch.object(socket.socket, "connect_ex"),
            patch.object(adapters, "snapshot", return_value="/pinned/snapshot"),
        ):
            model = bridge.load_model("laya", Path("/cache"))
            result = model.predict(ROW, "synthetic text")
            self.assertEqual(result.scores, dict.fromkeys(bridge.LABELS, 0.2))
            self.assertEqual(model.questions["urgent"]["criteria"], {"A": "yes", "B": "no"})
            load.assert_called_once_with(
                "/pinned/snapshot", device="cpu", backend="eager", vegaml=False
            )
            torch.set_num_threads.assert_called_once_with(2)
            torch.set_num_interop_threads.assert_called_once_with(1)
            self.assertEqual(os.environ["HF_HUB_CACHE"], "/cache")
            self.assertEqual(os.environ["HF_HUB_OFFLINE"], "1")
            self.assertEqual(os.environ["TRANSFORMERS_OFFLINE"], "1")
            with self.assertRaises(OSError):
                socket.socket.connect(None, ("127.0.0.1", 1234))
            with self.assertRaises(OSError):
                socket.socket.connect_ex(None, ("example.invalid", 443))
            model.model.predict = lambda *_: {
                "answers": {label: {"probabilities": {"A": 0.2}} for label in bridge.LABELS},
                "usage": {"truncated": True},
            }
            self.assertEqual(model.predict(ROW, "synthetic text").status, "unknown")
            self.assertEqual(model.predict(ROW | {"language": "und"}, "text").status, "unknown")

    def test_strands_native_context_check_is_retained(self):
        model = object.__new__(adapters.StrandsAdapter)
        model.style = "noul"
        model.questions = adapters.question_schema()
        model.request_class = lambda **kwargs: SimpleNamespace(**kwargs)
        model.model = SimpleNamespace(
            evaluate=lambda _: SimpleNamespace(
                model_dump=lambda: {"answers": {label: {"noul": 0.3} for label in bridge.LABELS}}
            ),
            tok=lambda text, **kwargs: {"input_ids": list(range(len(text)))},
            model=SimpleNamespace(config=SimpleNamespace(max_length=500)),
        )
        prompting = SimpleNamespace(
            render_state=lambda text: text,
            render_question=lambda _: SimpleNamespace(text="question"),
        )
        with patch.dict(sys.modules, {"strands_decider.prompting": prompting}):
            self.assertEqual(model.predict(ROW, "short text").status, "ok")
            self.assertEqual(model.predict(ROW, "x" * 500).status, "unknown")

    def test_gliner_native_context_check_and_language_are_retained(self):
        model = object.__new__(adapters.GlinerAdapter)
        model.schema = object()
        model.classifier = SimpleNamespace(
            score=lambda *_: SimpleNamespace(
                probability=lambda *args: 0.4, tasks={key: {} for key in bridge.LABELS}
            )
        )
        model.model = SimpleNamespace(
            processor=SimpleNamespace(
                tokenizer=lambda text, **kwargs: {"input_ids": list(range(len(text)))}
            )
        )
        self.assertEqual(model.predict(ROW, "short").status, "ok")
        self.assertEqual(model.predict(ROW, "x" * 257).status, "unknown")
        self.assertEqual(model.predict(ROW | {"language": "und"}, "short").status, "unknown")


if __name__ == "__main__":
    unittest.main()
