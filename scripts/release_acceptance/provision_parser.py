#!/usr/bin/env python3
"""Explicit bounded parser download into a NEW private cache; never shared state.

Assets are for a private acceptance cache only. Do not redistribute the font or
weights; upstream repository license metadata does not establish font clearance.
"""

import argparse
import hashlib
import json
import os
import shutil
import signal
import sys
import time
import urllib.request
from pathlib import Path

MANIFEST = Path(__file__).with_name("parser-assets.json")


def provision(target, receipt, tokenizer=False):
    manifest_path = MANIFEST.with_name("tokenizer-assets.json") if tokenizer else MANIFEST
    manifest = json.loads(manifest_path.read_text())
    assert manifest["total_bytes"] == (698882 if tokenizer else 575283366)
    assert sum(a["size"] for a in manifest["assets"]) == manifest["total_bytes"]
    target.mkdir(mode=0o700, parents=True)  # refuse reuse, even if empty
    records = []
    started = time.monotonic()
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError("download cap")))
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: sys.exit(130))
    signal.alarm(60 if tokenizer else 600)
    try:
        for asset in manifest["assets"]:
            relative = Path(asset["path"])
            assert not relative.is_absolute() and ".." not in relative.parts
            path = target / relative
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            sha256 = hashlib.sha256()
            git_sha1 = hashlib.sha1(f"blob {asset['size']}\0".encode())
            count = 0
            with (
                urllib.request.urlopen(asset["url"], timeout=30) as response,
                path.open("xb") as output,
            ):
                while block := response.read(min(1024 * 1024, asset["size"] - count + 1)):
                    count += len(block)
                    if count > asset["size"]:
                        raise ValueError("asset exceeds pinned size")
                    output.write(block)
                    sha256.update(block)
                    git_sha1.update(block)
            assert count == asset["size"], asset["path"]
            if "sha256" in asset:
                assert sha256.hexdigest() == asset["sha256"], asset["path"]
            else:
                assert git_sha1.hexdigest() == asset["git_sha1"], asset["path"]
            records.append({**asset, "actual_sha256": sha256.hexdigest()})
            print(f"VERIFIED {asset['path']} {count} bytes", flush=True)
        if tokenizer:
            refs = target / "models--sentence-transformers--all-MiniLM-L6-v2/refs"
            refs.mkdir()
            (refs / "main").write_text("1110a243fdf4706b3f48f1d95db1a4f5529b4d41")
        signal.alarm(0)
        receipt.write_text(
            json.dumps(
                {
                    "total_bytes": sum(a["size"] for a in records),
                    "seconds": round(time.monotonic() - started, 2),
                    "assets": records,
                    "font_provenance": "Upstream default FZYTK.TTF from RapidAI/RapidOCR v3.8.0; "
                    "repository metadata says Apache License 2.0; "
                    "separate font licensing unverified; "
                    "private test cache only, no redistribution.",
                },
                indent=2,
            )
            + "\n"
        )
    except BaseException:
        shutil.rmtree(target)
        raise
    finally:
        signal.alarm(0)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--target", type=Path, required=True)
    p.add_argument("--receipt", type=Path, required=True)
    p.add_argument("--tokenizer-only", action="store_true", help="698882 bytes, 60s cap")
    args = p.parse_args()
    if not __debug__:
        p.error("asset verification requires Python without optimization")
    if args.target.exists() or args.receipt.exists():
        p.error("target and receipt must be new paths")
    os.umask(0o077)
    provision(args.target.resolve(), args.receipt.resolve(), args.tokenizer_only)
