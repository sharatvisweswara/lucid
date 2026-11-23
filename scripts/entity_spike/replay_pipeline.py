"""Compare final validation code using retained responses only; network calls are forbidden."""

import argparse
import asyncio
import collections
import hashlib
import json
from pathlib import Path

from hermione.config import settings
from hermione.understanding.entities import REVISION, extract_view_mentions
from hermione.understanding.runtime import LocalRuntime
from hermione.understanding.views import View


async def replay(root):
    records = [json.loads(line) for line in (root / "raw.private.jsonl").read_text().splitlines()]
    cache = {
        row["key"]: row for row in records if row["kind"] == "attempt" and row["status"] == "ok"
    }
    inputs = json.loads((root / "inputs.private.json").read_text())
    protocol = json.loads((root / "protocol.json").read_text())
    settings.understanding_extractor_model = protocol["models"]["nuextract"]
    misses, calls = [], []

    class Replay(LocalRuntime):
        async def post(self, path, payload, *, inference=True):
            key = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
            calls.append(key)
            if key not in cache:
                misses.append(key)
                raise RuntimeError("uncaptured_request_forbidden")
            return cache[key]["response"]

    reports = []
    for row in inputs:
        raw = row["views"]["clean"]
        view = View(
            raw["text"], tuple(raw["offsets"]), len(row["text"]), row["coverage"]["complete"]
        )
        report = await extract_view_mentions(view, Replay())
        reports.append({"case": row["case"], "cohort": row["cohort"], "report": report})
    assert not misses, f"Replay required {len(misses)} new requests; inference was not run"
    output = {
        "revision": REVISION,
        "cases": len(reports),
        "responses_reused": len(calls),
        "unique_responses": len(set(calls)),
        "network_calls": 0,
        "results": reports,
    }
    (root / "final-replay.private.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n"
    )
    summary = []
    for cohort in ["previous_24", "fresh_8"]:
        items = [row for row in reports if row["cohort"] == cohort]
        mentions = [mention for row in items for mention in row["report"]["mentions"]]
        rejected = [item for row in items for item in row["report"]["rejected"]]
        windows = [window for row in items for window in row["report"]["windows"]]
        summary.append(
            {
                "cohort": cohort,
                "cases": len(items),
                "statuses": dict(collections.Counter(row["report"]["status"] for row in items)),
                "mentions": len(mentions),
                "rejected": len(rejected),
                "rejection_reasons": dict(
                    collections.Counter(item["reason"] for item in rejected)
                ),
                "windows": len(windows),
                "failed_windows": sum(window["status"] != "succeeded" for window in windows),
                "source_context_recovered": sum(
                    mention["support_origin"] == "source_literal_context" for mention in mentions
                ),
                "bounded_selection_cases": sum(
                    bool(row["report"]["coverage"].get("candidate_limit_reached")) for row in items
                ),
            }
        )
    (root / "summary.json").write_text(
        json.dumps({"summary": summary, "revision": REVISION, "replay_network_calls": 0}, indent=2)
        + "\n"
    )
    print(json.dumps(summary, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-dir", required=True, type=Path)
    args = parser.parse_args()
    asyncio.run(replay(args.private_dir))


if __name__ == "__main__":
    main()
