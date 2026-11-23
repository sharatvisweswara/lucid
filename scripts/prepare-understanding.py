"""Prepare the approved 8K Tev alias from cached weights, without inference."""

import argparse
import json
import re
import urllib.error
import urllib.request
from urllib.parse import urlsplit

SOURCE = "tev1:0.8b-mxfp8"
TARGET = "hermione-tev-8k"
CONTEXT = 8192


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def prepare(base_url: str) -> dict:
    parsed = urlsplit(base_url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Use an Ollama root URL without credentials or query parameters")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirects())

    def post(path, payload):
        request = urllib.request.Request(
            base_url.rstrip("/") + path,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(request, timeout=60) as response:
            raw = response.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise ValueError("Ollama metadata response exceeded its bound")
            return json.loads(raw)

    # Refuse an absent source rather than allowing create to pull weights.
    source = post("/api/show", {"model": SOURCE})
    if "decision" not in source.get("capabilities", []):
        raise ValueError("Cached source is not a decision model")
    result = post(
        "/api/create",
        {"model": TARGET, "from": SOURCE, "stream": False, "parameters": {"num_ctx": CONTEXT}},
    )
    if result.get("status") != "success":
        raise ValueError("Ollama did not confirm alias creation")
    target = post("/api/show", {"model": TARGET})
    match = re.search(r"(?m)^num_ctx\s+(\d+)\s*$", target.get("parameters", ""))
    if not match or int(match[1]) != CONTEXT or "decision" not in target.get("capabilities", []):
        raise ValueError("Prepared model does not have the expected 8K decision configuration")
    return {"model": TARGET, "source": SOURCE, "context": CONTEXT, "inference": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    args = parser.parse_args()
    try:
        print(json.dumps(prepare(args.base_url)))
    except (ValueError, OSError, urllib.error.HTTPError):
        raise SystemExit(
            "Could not prepare the cached 8K decision model. Check Ollama and its cached source."
        ) from None


if __name__ == "__main__":
    main()
