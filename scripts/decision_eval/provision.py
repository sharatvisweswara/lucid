"Explicit, pinned weight provisioning; never called implicitly by evaluation."

import argparse
import hashlib
import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_XET"] = "1"

REPOS = {
    "laya": "convaiinnovations/laya",
    "gliner": "fastino/GLiNER2.5-Decide",
    "strands": "StrandsAgents/strands-decider-2B-qwen3.5-v1-2610",
    "strands-base": "Qwen/Qwen3.5-2B-Base",
}


def provision(names, cache, budget):
    from huggingface_hub import hf_hub_download

    manifest = json.loads((ROOT / "evidence/upstream-models.json").read_text())
    selected = []
    for name in names:
        repo = REPOS[name]
        entry = manifest[repo]
        for f in entry["files"]:
            path = f["name"]
            # English root only; no task-tuned or multilingual extra checkpoints.
            if name == "laya" and path.startswith(("multilingual/", "typed-decisions/")):
                continue
            if path.startswith(("assets/", "eval/", "training/")) or path == "SKILL.md":
                continue
            if (
                path.endswith((".json", ".safetensors", ".txt", ".jinja", ".md"))
                or path == "LICENSE"
            ):
                # Do not execute upstream Python code; use pinned installed wheels.
                selected.append((name, repo, entry["revision"], path, f["bytes"]))
    total = sum(row[4] for row in selected)
    if total > budget:
        raise ValueError(f"{total} artifact bytes exceeds budget {budget}")
    if shutil.disk_usage(cache.parent).free < total + 10_000_000_000:
        raise ValueError("Insufficient free disk (requires artifact size + 10 GB reserve)")
    print(f"Provisioning {total:,} bytes, weights within 10 GB initial budget", flush=True)
    receipt = []
    for name, repo, revision, path, size in selected:
        print(f"{name}: {path} ({size:,} bytes)", flush=True)
        target = Path(hf_hub_download(repo, path, revision=revision, cache_dir=cache))
        digest = hashlib.file_digest(target.open("rb"), "sha256").hexdigest()
        receipt.append(
            {
                "candidate": name,
                "repo": repo,
                "revision": revision,
                "file": path,
                "bytes": target.stat().st_size,
                "sha256": digest,
            }
        )
        if target.stat().st_size != size:
            raise ValueError(f"Unexpected artifact length: {path}")
    cache.mkdir(parents=True, exist_ok=True)
    (cache.parent / "provision-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", choices=REPOS, default=list(REPOS))
    parser.add_argument("--cache", type=Path, default=ROOT / ".cache/hub")
    parser.add_argument("--budget-bytes", type=int, default=10_000_000_000)
    args = parser.parse_args()
    args.cache.parent.mkdir(parents=True, exist_ok=True)
    provision(args.models, args.cache, args.budget_bytes)
