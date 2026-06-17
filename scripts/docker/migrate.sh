#!/bin/sh
set -eu

# Explicit migration step: relational schema via alembic, then procrastinate's
# task-queue schema. --no-sync runs from the image's pre-built venv.
uv run --no-sync alembic upgrade head
uv run --no-sync hermione db apply-queue-schema
