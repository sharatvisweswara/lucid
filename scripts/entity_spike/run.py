"""Bounded local-only spike runner. Never queues, reprocesses or edits app records."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import threading
import time
import urllib.request
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-dir", type=Path, required=True)
    parser.add_argument("--driver", type=Path)
    args = parser.parse_args()
    root = args.private_dir.resolve()
    os.umask(0o077)

    def read(name):
        return json.loads((root / name).read_text())

    def save(name, data):
        temp = root / (name + ".next")
        temp.write_text(json.dumps(data, indent=2) + "\n")
        temp.replace(root / name)

    def api(path, payload=None):
        request = urllib.request.Request(
            "http://127.0.0.1:11434" + path,
            data=json.dumps(payload).encode() if payload else None,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)

    def snapshot():
        values = subprocess.check_output(
            ["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level", "vm.swapusage"],
            text=True,
            timeout=3,
        ).splitlines()
        return {
            "time": time.monotonic(),
            "pressure": int(values[0]),
            "swap_mib": float(re.search(r"used = ([\d.]+)M", values[1])[1]),
            "models": api("/api/ps")["models"],
        }

    for name, digest in read("freeze.json").items():
        assert hashlib.sha256(Path(name).read_bytes()).hexdigest() == digest, "frozen_file_changed"
    assert not (root / "completion.json").exists(), "study_already_settled"
    protocol, rows = read("protocol.json"), read("inputs.private.json")
    tags = api("/api/tags")["models"]
    selected = {}
    for kind, model in protocol["models"].items():
        tag = next(
            (item for item in tags if item["name"] == model or item["name"] == model + ":latest"),
            None,
        )
        assert tag is not None, "required_model_not_cached"
        shown = api("/api/show", {"model": model})
        if kind == "classifier":
            assert re.search(r"num_ctx\s+8192\b", shown.get("parameters", "")), (
                "classifier_context_mismatch"
            )
        selected[kind] = {"tag": tag, "show": shown}
    save("model-identities.json", selected)
    all_samples, interruptions = [], []
    complete = False
    guard = protocol["guard"]
    for recovery in range(guard["resource_retries"] + 1):
        # Do not forcibly unload unrelated models. Wait boundedly for a quiet admission window.
        quiet = False
        for _ in range(120):
            sample = snapshot()
            if sample["pressure"] == 1 and not sample["models"]:
                quiet = True
                break
            time.sleep(1)
        if not quiet:
            interruptions.append({"code": "no_quiet_window", "recovery": recovery})
            break
        ledger = root / "raw.private.jsonl"
        previous = (
            [json.loads(line) for line in ledger.read_text().splitlines()]
            if ledger.exists()
            else []
        )
        cache = {
            item["key"]: item
            for item in previous
            if item["kind"] == "attempt" and item["status"] in {"ok", "http_failed"}
        }
        data = {"protocol": protocol, "rows": rows, "cache": cache}
        if (root / "classification-cache.private.json").exists():
            data.update(
                defer_classifier=True,
                classifications=read("classification-cache.private.json"),
            )
        code = (
            (args.driver or (Path(__file__).parent / "driver.py"))
            .read_text()
            .replace('"__DATA_JSON__"', repr(json.dumps(data, ensure_ascii=False)))
        )
        state = {"pid": None, "last": time.monotonic(), "complete": False, "error": None}
        out, err = ledger.open("a"), (root / "stderr.log").open("a")
        process = subprocess.Popen(
            ["docker", "exec", "-i", "hermione-walkthrough-api-1", "/app/.venv/bin/python", "-"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=err,
            text=True,
            bufsize=1,
        )

        def consume(process=process, out=out, state=state):
            try:
                for line in process.stdout:
                    out.write(line)
                    out.flush()
                    item = json.loads(line)
                    if item["kind"] == "pid":
                        state["pid"] = item["pid"]
                    if item["kind"] == "started":
                        state["last"] = time.monotonic()
                    if item["kind"] == "complete":
                        state["complete"] = True
                    if item["kind"] in {"case_complete", "classification_complete"}:
                        print(
                            json.dumps(
                                {
                                    key: item[key]
                                    for key in ["kind", "case", "arm", "status", "selected"]
                                    if key in item
                                }
                            ),
                            flush=True,
                        )
            except Exception as exc:
                state["error"] = type(exc).__name__

        thread = threading.Thread(target=consume, daemon=True)
        thread.start()
        process.stdin.write(code)
        process.stdin.close()
        baseline = snapshot()
        warning, started = None, time.monotonic()
        while process.poll() is None:
            sample = snapshot()
            all_samples.append(sample)
            owned = [
                item
                for item in sample["models"]
                if item["name"]
                in {
                    model if ":" in model else model + ":latest"
                    for model in protocol["models"].values()
                }
            ]
            allocation = sum(max(item.get("size", 0), item.get("size_vram", 0)) for item in owned)
            warning = (
                (warning if warning is not None else sample["time"])
                if sample["pressure"] >= 2
                else None
            )
            if sample["pressure"] >= guard["critical_pressure"]:
                state["error"] = "critical_pressure"
            elif sample["swap_mib"] - baseline["swap_mib"] >= guard.get(
                "absolute_swap_growth_mib", float("inf")
            ):
                state["error"] = "swap_growth_cap"
            elif (
                warning is not None
                and sample["time"] - warning >= guard["warning_seconds"]
                and sample["swap_mib"] - baseline["swap_mib"] >= guard["swap_growth_mib"]
            ):
                state["error"] = "warning_and_swap"
            elif allocation > guard["owned_allocation_gib"] * 2**30:
                state["error"] = "owned_allocation_cap"
            elif time.monotonic() - state["last"] > 160:
                state["error"] = "request_deadline"
            elif time.monotonic() - started > guard["run_seconds"]:
                state["error"] = "run_deadline"
            if state["error"]:
                if state["pid"]:
                    subprocess.run(
                        [
                            "docker",
                            "exec",
                            "hermione-walkthrough-api-1",
                            "/app/.venv/bin/python",
                            "-c",
                            "import os,signal;os.kill(" + str(state["pid"]) + ",signal.SIGTERM)",
                        ],
                        capture_output=True,
                        timeout=10,
                    )
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.terminate()
                break
            time.sleep(0.5)
        thread.join(timeout=5)
        out.close()
        err.close()
        process.wait(timeout=10)
        save("resources.json", all_samples)
        if state["complete"]:
            complete = True
            break
        code = state["error"] or "driver_exit"
        interruptions.append({"code": code, "recovery": recovery, "exitcode": process.returncode})
        print("Interrupted: " + code, flush=True)
        if code not in {
            "critical_pressure",
            "warning_and_swap",
            "owned_allocation_cap",
            "request_deadline",
            "swap_growth_cap",
        }:
            break
    save(
        "completion.json",
        {"complete": complete, "interruptions": interruptions, "final": snapshot()},
    )
    print(json.dumps({"complete": complete, "interruptions": interruptions}), flush=True)


if __name__ == "__main__":
    main()
