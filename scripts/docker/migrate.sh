#!/bin/sh
set -eu

# Structural validation only; an offline model must not prevent library access.
uv run --no-sync python scripts/docker/check_config.py

# Explicit migration step: relational schema (Alembic, including source-type
# seeding) then procrastinate's task-queue schema, both idempotent.
# --no-sync runs from the image's pre-built venv without re-resolving.
exec uv run --no-sync hermione-migrate
