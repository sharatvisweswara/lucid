"""Evaluate frozen core modules in a disposable process without changing the app."""

import asyncio
import hashlib
import json
import os
import signal
import sys
import time
import types

DATA = json.loads("__DATA_JSON__")
MODULES = json.loads("__MODULE_SOURCES_JSON__")
for name, source in MODULES.items():
    module = types.ModuleType(name)
    module.__file__ = "<frozen-pipeline-comparison>"
    module.__package__ = name.rsplit(".", 1)[0]
    sys.modules[name] = module
    exec(compile(source, module.__file__, "exec"), module.__dict__)

from hermione.db import engine  # noqa: E402
from hermione.understanding.entities import extract_view_mentions  # noqa: E402
from hermione.understanding.runtime import LocalRuntime  # noqa: E402
from hermione.understanding.views import View  # noqa: E402


def emit(value):
    print(json.dumps(value, ensure_ascii=False), flush=True)


class Recorded(LocalRuntime):
    async def post(self, path, payload, *, inference=True):
        key = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        cached = DATA.get("cache", {}).get(key)
        if cached is not None:
            return cached["response"]
        emit({"kind": "started", "case": self.case, "phase": "entity_pipeline", "key": key})
        start = time.monotonic()
        record = {
            "kind": "attempt",
            "case": self.case,
            "phase": "entity_pipeline",
            "key": key,
            "path": path,
            "request": payload,
        }
        try:
            result = await super().post(path, payload, inference=inference)
            record.update(status="ok", response=result)
            return result
        except asyncio.CancelledError:
            record.update(status="interrupted", code="cancelled")
            raise
        except Exception as exc:
            record.update(status="failed", code=type(exc).__name__)
            raise
        finally:
            record["seconds"] = time.monotonic() - start
            emit(record)


async def main():
    emit({"kind": "pid", "pid": os.getpid()})
    for row in DATA["rows"]:
        runtime = Recorded()
        runtime.case = row["case"]
        raw = row["views"]["clean"]
        view = View(
            raw["text"], tuple(raw["offsets"]), len(row["text"]), row["coverage"]["complete"]
        )
        start = time.monotonic()
        report = await extract_view_mentions(view, runtime)
        emit(
            {
                "kind": "case_complete",
                "case": row["case"],
                "arm": "implemented_pipeline",
                "status": report["status"],
                "report": report,
                "seconds": time.monotonic() - start,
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
