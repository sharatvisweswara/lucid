#!/bin/sh
set -eu

# Explicit migration step: relational schema (Alembic, including source-type
# seeding) then procrastinate's task-queue schema, both idempotent.
# --no-sync runs from the image's pre-built venv without re-resolving.
exec uv run --no-sync hermione-migrate
