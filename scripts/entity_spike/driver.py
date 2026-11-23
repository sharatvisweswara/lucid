"""Injected into a separate backend process; only shared admission reads its DB."""

import asyncio
import hashlib
import json
import os
import signal
import time

import httpx

from hermione.db import engine
from hermione.understanding.admission import model_slot

DATA = json.loads("__DATA_JSON__")
PROTOCOL = DATA["protocol"]
CACHE = DATA.get("cache", {})


def emit(value):
    print(json.dumps(value, ensure_ascii=False), flush=True)


async def request(client, case, phase, path, payload):
    key = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()
    if key in CACHE:
        return CACHE[key], key
    emit({"kind": "started", "case": case, "phase": phase, "key": key})
    started = time.monotonic()
    record = {
        "kind": "attempt",
        "case": case,
        "phase": phase,
        "key": key,
        "path": path,
        "request": payload,
    }
    try:
        async with (
            model_slot(timeout=60),
            client.stream(
                "POST", "http://host.docker.internal:11434" + path, json=payload
            ) as response,
        ):
            body = bytearray()
            async for part in response.aiter_bytes():
                body.extend(part)
                if len(body) > 1024 * 1024:
                    raise ValueError("response_too_large")
            record.update(http_status=response.status_code, response_text=body.decode())
        record["response"] = json.loads(record["response_text"])
        record["status"] = "ok" if record["http_status"] == 200 else "http_failed"
    except asyncio.CancelledError:
        record.update(status="interrupted", code="cancelled")
        record["seconds"] = time.monotonic() - started
        emit(record)
        raise
    except Exception as exc:
        record.update(status="failed", code=type(exc).__name__)
    record["seconds"] = time.monotonic() - started
    emit(record)
    CACHE[key] = record
    return record, key


async def main():
    emit({"kind": "pid", "pid": os.getpid()})
    classifications = {}
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=90) as client:
        for row in DATA["rows"]:
            if DATA.get("defer_classifier"):
                result = DATA.get("classifications", {}).get(row["case"])
                if result is None:
                    result = {
                        "kind": "classification_complete",
                        "case": row["case"],
                        "scores": {},
                        "selected": [],
                        "request_refs": [],
                        "status": "unavailable",
                        "code": "resource_budget_deferred",
                    }
                classifications[row["case"]] = result
                emit(result)
                continue
            scores, refs = {}, []
            for spec in PROTOCOL["classes"]:
                payload = {
                    "model": PROTOCOL["models"]["classifier"],
                    "state": row["views"]["clean"]["text"],
                    "keep_alive": 0,
                    "questions": {
                        spec["id"]: {"type": "noul", "instructions": spec["instructions"]}
                    },
                }
                record, key = await request(
                    client, row["case"], "classification", "/v1/systemone", payload
                )
                refs.append(key)
                if record["status"] == "ok":
                    try:
                        value = record["response"]["answers"][spec["id"]]["noul"]
                        import math

                        assert (
                            type(value) in (int, float)
                            and math.isfinite(value)
                            and 0 <= value <= 1
                        )
                        scores[spec["id"]] = value
                    except (KeyError, TypeError, AssertionError):
                        pass
            result = {
                "kind": "classification_complete",
                "case": row["case"],
                "scores": scores,
                "selected": [name for name, value in scores.items() if value >= 0.5],
                "request_refs": refs,
                "status": "ok" if len(scores) == len(PROTOCOL["classes"]) else "unavailable",
            }
            classifications[row["case"]] = result
            emit(result)
        for arm in PROTOCOL["arms"]:
            is_llama = arm.startswith("llama_")
            for row in DATA["rows"]:
                view_name = "raw" if arm.endswith("_raw") else "clean"
                text = row["views"][view_name]["text"]
                instructions = PROTOCOL["instructions"]
                cls = classifications[row["case"]]
                if "class_guided" in arm:
                    if cls["status"] != "ok":
                        emit(
                            {
                                "kind": "case_complete",
                                "case": row["case"],
                                "arm": arm,
                                "status": "classification_unavailable",
                            }
                        )
                        continue
                    selected = [
                        spec for spec in PROTOCOL["classes"] if spec["id"] in cls["selected"]
                    ]
                    if selected:
                        instructions += (
                            "\nAdditional document categories (not guarantees of entity "
                            "identity):\n"
                        ) + "\n".join(
                            spec["id"] + ": " + spec["summary_focus"] for spec in selected
                        )
                        instructions += (
                            "\nUse these only to help identify source-supported roles. Do not "
                            "extract order IDs, dates or amounts as named entities, and do not"
                            " invent category-specific entities."
                        )
                options = {
                    "temperature": 0,
                    "seed": 17,
                    "num_thread": 2,
                    "num_predict": PROTOCOL["output_tokens"],
                    "num_ctx": PROTOCOL["llama_context"]
                    if is_llama
                    else PROTOCOL["nuextract_context"],
                }
                messages = (
                    [
                        {"role": "system", "content": instructions},
                        {"role": "user", "content": text},
                    ]
                    if is_llama
                    else [
                        {
                            "role": "template",
                            "content": json.dumps(
                                {
                                    "entities": [
                                        {
                                            "name": "verbatim-string",
                                            "type": PROTOCOL["types"],
                                            "role": PROTOCOL["roles"],
                                            "evidence": "verbatim-string",
                                        }
                                    ]
                                }
                            ),
                        },
                        {"role": "instructions", "content": instructions},
                        {"role": "user", "content": text},
                    ]
                )
                payload = {
                    "model": PROTOCOL["models"]["llama" if is_llama else "nuextract"],
                    "stream": False,
                    "think": False,
                    "keep_alive": 0,
                    "messages": messages,
                    "options": options,
                }
                if is_llama:
                    payload["format"] = PROTOCOL["schema"]
                record, key = await request(client, row["case"], arm, "/api/chat", payload)
                response = record.get("response", {})
                status = (
                    "ok"
                    if record["status"] == "ok"
                    and response.get("done") is True
                    and response.get("done_reason") == "stop"
                    else "incomplete_or_failed"
                )
                emit(
                    {
                        "kind": "case_complete",
                        "case": row["case"],
                        "arm": arm,
                        "status": status,
                        "request_ref": key,
                        "view": view_name,
                        "selected_classes": cls["selected"],
                        "done_reason": response.get("done_reason"),
                        "seconds": record["seconds"],
                    }
                )
    emit({"kind": "complete"})


async def entry():
    task = asyncio.create_task(main())
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, task.cancel)
    try:
        await task
    except asyncio.CancelledError:
        emit({"kind": "cancelled"})
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(entry())
