"""Run a frozen private dataset through existing local D3 admission, without writes."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from protocol import QUESTIONS, VERSION, fingerprint, score

from hermione.config import settings
from hermione.understanding.runtime import LocalRuntime, RuntimeFailure


def private_json(path, value):
    temporary = path.with_suffix(path.suffix + ".new")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False))
    temporary.chmod(0o600)
    temporary.replace(path)


async def main(root):
    dataset = json.loads((root / "dataset.json").read_text())
    assert len(dataset["cases"]) <= 64 and len(dataset["records"]) <= 48
    assert dataset["rubric_version"] == VERSION
    assert settings.understanding_classifier_context == 8192
    assert urlsplit(settings.understanding_base_url).hostname in {
        "host.docker.internal",
        "localhost",
        "127.0.0.1",
    }
    results = {
        "version": VERSION,
        "dataset_sha256": fingerprint(dataset),
        "requests": [],
        "status": "running",
    }
    runtime = LocalRuntime()
    results["classifier"] = await runtime.check_classifier()
    results["rubric"] = QUESTIONS
    started = time.monotonic()
    completed = set()
    # Resume only precisely identical inputs, model identity and rubric. Never
    # silently replace previous failed raw evidence with an apparently clean run.
    if (root / "raw-results.json").exists():
        previous = json.loads((root / "raw-results.json").read_text())
        assert previous["dataset_sha256"] == results["dataset_sha256"]
        assert previous["classifier"] == results["classifier"]
        results = previous
        completed = {
            (r["case_id"], r["orientation"], r["question"])
            for r in results["requests"]
            if r["status"] == "ok"
        }
    async with asyncio.timeout(900):
        for case in dataset["cases"]:
            for orientation in ["AB", "BA"]:
                state = dataset["model_inputs"][case["id"]][orientation]
                state_text = json.dumps(state, ensure_ascii=False)
                for question, instructions in QUESTIONS.items():
                    key = (case["id"], orientation, question)
                    if key in completed:
                        continue
                    while (root / "pause").exists():
                        await asyncio.sleep(2)
                    for attempt in range(2):
                        entry = {
                            "case_id": case["id"],
                            "orientation": orientation,
                            "question": question,
                            "attempt": attempt + 1,
                            "input_sha256": fingerprint(
                                {"state": state, "instructions": instructions}
                            ),
                            "state_utf8_bytes": len(state_text.encode()),
                        }
                        call_started = time.monotonic()
                        try:
                            raw = await runtime.post(
                                "/v1/systemone",
                                {
                                    "model": settings.understanding_classifier_model,
                                    "state": state_text,
                                    "keep_alive": "30s",
                                    "questions": {
                                        question: {"type": "noul", "instructions": instructions}
                                    },
                                },
                            )
                            entry["raw"] = raw
                            entry["score"] = score(raw, question)
                            entry["status"] = "ok"
                        except (RuntimeFailure, ValueError) as error:
                            entry.update(status="error", code=str(error))
                        entry["seconds"] = round(time.monotonic() - call_started, 6)
                        results["requests"].append(entry)
                        results["elapsed_seconds"] = round(time.monotonic() - started, 3)
                        private_json(root / "raw-results.json", results)
                        if entry["status"] == "ok":
                            completed.add(key)
                            break
                        await asyncio.sleep(2)
                print(
                    json.dumps(
                        {
                            "case": case["id"],
                            "orientation": orientation,
                            "successful_judgments": len(completed),
                        }
                    ),
                    flush=True,
                )
    results["status"] = "complete"
    results["elapsed_seconds"] = round(time.monotonic() - started, 3)
    private_json(root / "raw-results.json", results)


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    os.umask(0o077)
    asyncio.run(main(directory))
