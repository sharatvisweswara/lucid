"""Deterministic shadow-core tests; no model downloads or inference.

Run with TEST_DATABASE_URL ending /hermione_shadow_core_test because the shared
conftest recreates its database even though this module's production code is DB-free.
"""

import asyncio
import json
import os
import signal
import subprocess
import sys
import time

import httpx
import pytest

from hermione.decisions import adapters, service
from hermione.decisions.contract import LABELS, OLLAMA_SEMANTICS, ProtocolError
from hermione.decisions.service import evaluate_shadow, validate_deciders

SEMANTICS = "deterministic_binary_indicator_not_probability"


def config(name="one", script="pass"):
    return {
        "id": name,
        "kind": "command",
        "model": "fixture-" + name,
        "revision": "rev1",
        "command": [sys.executable, "-c", script, name],
    }


def response(scores=0.9, status="ok", **extra):
    return {
        "status": status,
        "revision": "rev1",
        "semantics": SEMANTICS,
        "scores": dict.fromkeys(LABELS, scores) if isinstance(scores, (float, int)) else scores,
        **extra,
    }


async def evaluate(configs, **kwargs):
    return await evaluate_shadow(
        subject="Subject",
        sender="a@example.invalid",
        body="Evidence",
        deciders=configs,
        timeout_seconds=kwargs.pop("timeout_seconds", 2),
        **kwargs,
    )


def stub(monkeypatch, outputs):
    async def run(decider, _payload):
        value = outputs[decider.id]
        if isinstance(value, Exception):
            raise value
        return adapters.parse_response(value, decider)

    monkeypatch.setattr(adapters, "command", run)


@pytest.mark.parametrize(
    ("votes", "decision"),
    [
        ([0.9], "yes"),
        ([0.1], "no"),
        ([0.9, 0.9, 0.1], "yes"),
        ([0.9, 0.1], "tie"),
        ([0.9, 0.1, 0.9, 0.1], "tie"),
        ([], "unknown"),
    ],
)
async def test_equal_weight_ensembles(monkeypatch, votes, decision):
    configs = [config(str(i)) for i in range(len(votes))]
    stub(monkeypatch, {str(i): response(v) for i, v in enumerate(votes)})
    report = await evaluate(configs)
    for label in LABELS:
        result = report["labels"][label]
        assert result["decision"] == decision
        assert result["participating"] == len(votes)
        assert result["value"] is ({"yes": True, "no": False}.get(decision))
    assert report["status"] == ("ok" if votes else "no_deciders")
    json.dumps(report, allow_nan=False)
    assert "confidence" not in report


async def test_independent_labels_neutral_and_degraded(monkeypatch):
    stub(
        monkeypatch,
        {
            "a": response(dict(zip(LABELS, [0.9, 0.1, 0.5, 0.9], strict=True))),
            "b": response(dict(zip(LABELS, [0.9, 0.9, 0.5, 0.1], strict=True))),
            "c": response(dict(zip(LABELS, [0.1, 0.1, 0.9, 0.1], strict=True))),
        },
    )
    report = await evaluate([config("a"), config("b"), config("c")])
    assert [v["value"] for v in report["labels"].values()] == [True, False, True, False]
    assert report["labels"]["needs_reply"]["abstain"] == 2
    assert report["labels"]["needs_reply"]["participating_ids"] == ["c"]
    assert report["labels"]["needs_reply"]["degraded"]
    assert not report["labels"]["promotional"]["degraded"]
    assert report["labels"]["promotional"]["agreement"] == 2 / 3
    assert report["degraded"]


async def test_all_neutral_has_no_participating_ids(monkeypatch):
    stub(monkeypatch, {"one": response(0.5)})
    report = await evaluate([config()])
    assert report["participating_ids"] == []
    assert report["labels"]["urgent"]["abstain"] == 1
    assert report["labels"]["urgent"]["failure"] == 0
    assert report["labels"]["urgent"]["decision"] == "unknown"


@pytest.mark.parametrize("failures", [1, 2])
async def test_partial_and_all_failures(monkeypatch, failures):
    outputs = {"a": response(0.9), "b": OSError("secret-token-body")}
    if failures == 2:
        outputs["a"] = RuntimeError("secret-token-body")
    stub(monkeypatch, outputs)
    report = await evaluate([config("a"), config("b")])
    result = report["labels"]["urgent"]
    assert result["value"] is (True if failures == 1 else None)
    assert result["failure"] == failures
    assert report["participating_ids"] == (["a"] if failures == 1 else [])
    assert report["degraded"]
    assert "secret-token-body" not in json.dumps(report)


async def test_intentional_unknown_preserves_safe_code(monkeypatch):
    stub(monkeypatch, {"one": response(status="unknown", code="native_context_incomplete")})
    report = await evaluate([config()])
    assert report["deciders"][0]["code"] == "native_context_incomplete"
    assert report["labels"]["urgent"]["abstain"] == 1
    assert report["labels"]["urgent"]["failure"] == 0


@pytest.mark.parametrize(
    "scores",
    [
        {},
        {"urgent": 0.5},
        dict.fromkeys(LABELS, float("nan")),
        dict.fromkeys(LABELS, float("inf")),
        dict.fromkeys(LABELS, True),
        dict.fromkeys(LABELS, None),
        dict.fromkeys(LABELS, -0.1),
        dict.fromkeys(LABELS, 1.1),
    ],
)
async def test_malformed_entire_response_is_nonvote(monkeypatch, scores):
    stub(monkeypatch, {"one": response(scores)})
    report = await evaluate([config()])
    assert report["deciders"][0]["code"] == "malformed_response"
    assert all(v["failure"] == 1 and v["value"] is None for v in report["labels"].values())


@pytest.mark.parametrize(
    "extra",
    [
        {"semantics": "source body secret"},
        {"semantics": []},
        {"revision": "wrong"},
        {"code": "secret-exception"},
        {"status": []},
    ],
)
async def test_malformed_provenance_never_persists(monkeypatch, extra):
    stub(monkeypatch, {"one": response(**extra)})
    report = await evaluate([config()])
    assert report["deciders"][0]["code"] == "malformed_response"
    assert "secret" not in json.dumps(report)


@pytest.mark.parametrize("kind", ["id", "command", "ollama"])
def test_duplicate_identities(kind):
    a, b = config("a"), config("b")
    if kind == "id":
        b["id"] = "a"
    elif kind == "command":
        b["command"] = a["command"]
    else:
        a = ollama_config()
        b = {
            **a,
            "id": "different",
            "base_url": "http://localhost:11434/",
            "revision": "a-different-claimed-revision",
        }
    with pytest.raises(ValueError, match="Duplicate"):
        validate_deciders([a, b])


def ollama_config(url="http://127.0.0.1:11434"):
    return {
        "id": "ollama",
        "kind": "ollama",
        "model": "local:tag",
        "revision": "sha256:abc",
        "base_url": url,
    }


@pytest.mark.parametrize(
    "url",
    [
        "https://cloud.invalid",
        "http://evil.invalid",
        "http://127.0.0.1.evil.invalid",
        "http://secret@localhost:11434",
        "http://localhost:11434/?secret=value",
        "http://localhost:11434/api",
        "http://localhost:999999",
        "http://[broken",
    ],
)
def test_local_only_sanitized_config(url):
    with pytest.raises(ValueError) as caught:
        validate_deciders([ollama_config(url)])
    assert url not in str(caught.value)
    assert caught.value.__cause__ is None


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:11434",
        "http://[::1]:11434",
        "http://host.docker.internal:11434",
    ],
)
def test_local_endpoints_allowed(url):
    normalized = validate_deciders([ollama_config(url)])
    assert validate_deciders(normalized) == normalized


@pytest.mark.parametrize(
    "field,value",
    [
        ("body", "x" * 2001),
        ("subject", "x" * 513),
        ("sender", "x" * 321),
        ("body_truncated", True),
        ("language", "fr"),
        ("body", ""),
    ],
)
async def test_incomplete_and_unsupported_skip_inference(monkeypatch, field, value):
    async def forbidden(*_args):
        pytest.fail("incomplete evidence must not infer")

    monkeypatch.setattr(adapters, "command", forbidden)
    args = {"subject": "s", "sender": "a", "body": "body", field: value}
    report = await evaluate_shadow(**args, deciders=[config()], timeout_seconds=1)
    assert report["status"] in {"incomplete_evidence", "unsupported_language", "missing_evidence"}
    assert not report["coverage"]["complete"]
    assert report["coverage"]["body_chars_sent"] == 0
    assert all(v["abstain"] == 1 for v in report["labels"].values())


async def test_busy_skips_and_cancellation_releases_slot(monkeypatch):
    entered = asyncio.Event()

    async def run(*_args):
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(adapters, "command", run)
    task = asyncio.create_task(evaluate([config()]))
    await entered.wait()
    report = await evaluate([config()])
    assert report["status"] == "busy"
    assert report["participating_ids"] == []
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    stub(monkeypatch, {"one": response()})
    assert (await evaluate([config()]))["status"] == "ok"


async def test_total_and_per_model_runtime_budgets(monkeypatch):
    calls = []

    async def slow(decider, _payload):
        calls.append(decider.id)
        await asyncio.sleep(1)

    monkeypatch.setattr(adapters, "command", slow)
    monkeypatch.setattr(service, "MAX_MODEL_SECONDS", 0.05)
    started = time.monotonic()
    report = await evaluate([config("a"), config("b"), config("c")], timeout_seconds=0.22)
    assert calls == ["a", "b", "c"]
    assert all(r["code"] == "timeout" for r in report["deciders"])
    assert time.monotonic() - started < 0.3
    report = await evaluate([config()], timeout_seconds=0.05)
    assert report["deciders"][0]["code"] == "budget_exhausted"


def script_response(data=None):
    return (
        "import json,sys; json.load(sys.stdin); print("
        + repr(json.dumps(data or response()))
        + ")"
    )


async def test_real_command_exact_stdin_and_safe_report():
    expected = {
        "subject": "Subject",
        "sender": "a@example.invalid",
        "body": "Evidence",
        "language": "und",
        "body_truncated": False,
    }
    script = (
        "import json,sys; value=json.load(sys.stdin); assert value == "
        + repr(expected)
        + "; print("
        + repr(json.dumps(response()))
        + ")"
    )
    report = await evaluate([config(script=script)])
    assert report["labels"]["urgent"]["value"] is True
    assert report["deciders"][0]["revision"] == "rev1"
    assert report["deciders"][0]["configured_revision"] == "rev1"
    assert report["deciders"][0]["observed_model"] is None
    serialized = json.dumps(report)
    assert script not in serialized and "Evidence" not in serialized
    assert "Subject" not in serialized and sys.executable not in serialized


@pytest.mark.parametrize(
    ("script", "code"),
    [
        ("print('not JSON secret-token')", "malformed_response"),
        (script_response() + "; print('{}')", "malformed_response"),
        (script_response() + "; raise SystemExit(3)", "unavailable"),
        ("import sys; sys.stdout.write('x'*1000000)", "output_limit"),
        ("import sys; sys.stderr.write('secret'*100000)", "output_limit"),
        ("import time; time.sleep(10)", "timeout"),
    ],
)
async def test_real_command_failures(script, code):
    started = time.monotonic()
    report = await evaluate([config(script=script)], timeout_seconds=0.5)
    assert report["deciders"][0]["code"] == code
    assert time.monotonic() - started < 0.8
    assert "secret-token" not in json.dumps(report)


@pytest.mark.parametrize(
    "raw",
    [
        '{"status":"ok","status":"error"}',
        "NaN",
        '{"status":"ok","scores":{"promotional":NaN}}',
    ],
)
def test_strict_json(raw):
    with pytest.raises(ProtocolError):
        adapters._json(raw)


async def wait_file(path):
    async with asyncio.timeout(2):
        while not path.exists():
            await asyncio.sleep(0.005)
    return [int(p) for p in path.read_text().split()]


def running(pid):
    result = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    return bool(result.stdout.strip()) and not result.stdout.strip().startswith("Z")


@pytest.mark.skipif(os.name != "posix", reason="POSIX private process group contract")
@pytest.mark.parametrize("end", ["success", "timeout", "cancel"])
async def test_owned_descendants_killed_even_after_success(tmp_path, end):
    pidfile = tmp_path / "pids"
    # Both processes keep stdout/stderr inherited: leader success must not hang on child EOF.
    script = (
        "import subprocess,sys,os,time,json; "
        "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); "
        f"open({str(pidfile)!r},'w').write(str(os.getpid())+' '+str(child.pid)); "
        "json.load(sys.stdin); print("
        + repr(json.dumps(response()))
        + ",flush=True); "
        + ("pass" if end == "success" else "time.sleep(60)")
    )
    task = asyncio.create_task(evaluate([config(script=script)], timeout_seconds=0.7))
    pids = await wait_file(pidfile)
    try:
        if end == "cancel":
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        else:
            report = await task
            assert report["deciders"][0]["status"] == ("ok" if end == "success" else "error")
        async with asyncio.timeout(2):
            while any(running(pid) for pid in pids):
                await asyncio.sleep(0.01)
    finally:
        if not task.done():
            task.cancel()
        for pid in pids:
            if running(pid):
                os.kill(pid, signal.SIGKILL)


async def test_ollama_local_transport_provenance_and_closure(monkeypatch):
    requests, options, clients = [], [], []
    original = httpx.AsyncClient

    def handle(request):
        requests.append(request)
        if request.url.path == "/api/tags":
            return httpx.Response(
                200, json={"models": [{"name": "local:tag", "digest": "sha256:abc"}]}
            )
        payload = json.loads(request.content)
        assert "keep_alive" not in payload
        assert payload["options"]["temperature"] == 0
        return httpx.Response(
            200,
            json={
                "model": "local:tag",
                "done": True,
                "done_reason": "stop",
                "prompt_eval_count": 512,
                "eval_count": 64,
                "message": {"content": json.dumps(dict.fromkeys(LABELS, 0.8))},
            },
        )

    def client(**kwargs):
        options.append(kwargs)
        instance = original(**kwargs, transport=httpx.MockTransport(handle))
        clients.append(instance)
        return instance

    monkeypatch.setattr(httpx, "AsyncClient", client)
    report = await evaluate([ollama_config()])
    assert [r.url.path for r in requests] == ["/api/tags", "/api/chat"]
    assert options[0]["trust_env"] is False and options[0]["follow_redirects"] is False
    assert clients[0].is_closed
    assert report["deciders"][0]["semantics"] == OLLAMA_SEMANTICS
    assert report["deciders"][0]["observed_model"] == "local:tag"
    assert report["labels"]["urgent"]["value"] is True


@pytest.mark.parametrize(
    "failure", ["redirect", "missing", "revision", "wrong_model", "length", "counts"]
)
async def test_ollama_fail_closed(monkeypatch, failure):
    requests, clients = [], []
    original = httpx.AsyncClient

    def handle(request):
        requests.append(request.url.path)
        if failure == "redirect":
            return httpx.Response(302, headers={"Location": "https://cloud.invalid/"})
        if request.url.path == "/api/tags":
            models = (
                []
                if failure == "missing"
                else [
                    {
                        "name": "local:tag",
                        "digest": ("wrong" if failure == "revision" else "sha256:abc"),
                    }
                ]
            )
            return httpx.Response(200, json={"models": models})
        return httpx.Response(
            200,
            json={
                "model": "other" if failure == "wrong_model" else "local:tag",
                "done": True,
                "done_reason": "length" if failure == "length" else "stop",
                "prompt_eval_count": None if failure == "counts" else 512,
                "eval_count": 64,
                "message": {"content": json.dumps(dict.fromkeys(LABELS, 0.8))},
            },
        )

    def client(**kwargs):
        instance = original(**kwargs, transport=httpx.MockTransport(handle))
        clients.append(instance)
        return instance

    monkeypatch.setattr(httpx, "AsyncClient", client)
    report = await evaluate([ollama_config()])
    assert report["labels"]["urgent"]["value"] is None
    assert clients[0].is_closed
    if failure in ("redirect", "missing", "revision"):
        assert requests == ["/api/tags"]


@pytest.mark.parametrize(
    "code",
    [
        "checkpoint_pin_mismatch",
        "checkpoint_incomplete",
        "checkpoint_missing",
        "checkpoint_metadata_invalid",
        "request_too_large",
        "invalid_arguments",
        "bridge_failed",
    ],
)
async def test_bridge_failure_codes_survive_without_raw_errors(monkeypatch, code):
    stub(
        monkeypatch,
        {"one": response(status="unavailable", code=code, error="do-not-retain-secret")},
    )
    report = await evaluate([config()])
    assert report["deciders"][0]["status"] == "unavailable"
    assert report["deciders"][0]["code"] == code
    assert report["labels"]["urgent"]["failure"] == 1
    assert "do-not-retain-secret" not in json.dumps(report)


def test_trivial_command_executable_alias_is_duplicate():
    first = config()
    second = {
        **first,
        "id": "other",
        "command": [os.path.realpath(sys.executable), *first["command"][1:]],
    }
    with pytest.raises(ValueError, match="Duplicate"):
        validate_deciders([first, second])


def test_ollama_implicit_latest_is_duplicate():
    first = {**ollama_config(), "model": "same"}
    with pytest.raises(ValueError, match="Duplicate"):
        validate_deciders([first, {**first, "id": "other", "model": "same:latest"}])
