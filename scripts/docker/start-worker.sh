#!/bin/sh
set -eu

# Structural validation only; an offline model must not prevent library access.
uv run --no-sync python scripts/docker/check_config.py

# Schema migrations run as the explicit `migrate` service before this starts;
# --no-sync runs the process from the image's pre-built venv without re-resolving.
exec uv run --no-sync hermione-worker
