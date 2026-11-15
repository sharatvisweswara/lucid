#!/usr/bin/env python3
"""Prove unchanged full-image PDF conversion/chunking works with network disabled."""

import argparse
import base64
import json
import subprocess
from pathlib import Path

from fixtures import text_pdf


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--backend", required=True)
    p.add_argument("--parser-cache", required=True, type=Path)
    p.add_argument("--report", required=True, type=Path)
    args = p.parse_args()
    if args.report.exists():
        p.error("report must be new")
    script = """import base64,json
from hermione.ingest.normalize import normalize
from hermione.ingest.chunk import chunk_document
from docling.datamodel.settings import settings
assert str(settings.artifacts_path)=='/var/cache/hermione/docling/models'
result=normalize(base64.b64decode(PDF),'application/pdf')
chunks=chunk_document(result.canonical_json)
assert 'violet cabinet' in result.markdown.lower() and '7319' in result.markdown
assert chunks and all(c.page==1 for c in chunks)
print(json.dumps({'network':'none','offline_pdf_parser':True,'canonical':bool(result.canonical_json),
                 'normalized_chars':len(result.markdown),'chunk_count':len(chunks),'text':result.markdown}))
""".replace("PDF", repr(base64.b64encode(text_pdf()).decode()))
    command = [
        "docker",
        "run",
        "--rm",
        "--pull",
        "never",
        "--network",
        "none",
        "--cpus",
        "2",
        "--memory",
        "4g",
        "-i",
        "-v",
        str(args.parser_cache.resolve()) + ":/var/cache/hermione:ro",
    ]
    for setting in [
        "DOCLING_ARTIFACTS_PATH=/var/cache/hermione/docling/models",
        "DOCLING_CACHE_DIR=/var/cache/hermione/docling",
        "HF_HOME=/var/cache/hermione/huggingface",
        "HF_HUB_OFFLINE=1",
        "TRANSFORMERS_OFFLINE=1",
        "OMP_NUM_THREADS=2",
    ]:
        command += ["-e", setting]
    command += ["--entrypoint", "/app/.venv/bin/python", args.backend, "-"]
    result = subprocess.run(command, input=script, text=True, capture_output=True, timeout=180)
    args.report.write_text(
        json.dumps(
            {
                "backend_local_image_id": args.backend,
                "exit_code": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "network": "none",
                "normal_parser_options": True,
            },
            indent=2,
        )
        + "\n"
    )
    print(result.stdout)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
