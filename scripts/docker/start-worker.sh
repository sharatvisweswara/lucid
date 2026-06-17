#!/bin/sh
set -eu

# Schema migrations run as the explicit `migrate` service before this starts;
# --no-sync runs the process from the image's pre-built venv without re-resolving.
exec uv run --no-sync hermione worker run
