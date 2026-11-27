#!/bin/sh
# Fresh local-only acceptance check. Requires an already built backend image.
# Creates and removes only its unique Compose project, volume, and private env file.
set -eu
umask 077
: "${LUCID_D1_IMAGE:?Set LUCID_D1_IMAGE to a locally built backend image}"
docker image inspect "$LUCID_D1_IMAGE" >/dev/null
repo_dir=$(pwd)
[ -f "$repo_dir/docker-compose.yml" ] || { echo 'Run from the repository root.' >&2; exit 1; }
fixture_dir=$(mktemp -d "${TMPDIR:-/tmp}/lucid-d1.XXXXXX")
COMPOSE_PROJECT_NAME="lucid-d1-$(date +%s)-$$"
export COMPOSE_PROJECT_NAME
export LUCID_ENV_FILE="$fixture_dir/operator.env"
export COMPOSE_FILE="$repo_dir/docker-compose.yml:$fixture_dir/override.yml"
cleanup() {
    # Only this script's generated project has ever used this volume.
    docker compose down --volumes --remove-orphans >/dev/null 2>&1 || true
    rm -rf "$fixture_dir"
}
trap cleanup EXIT HUP INT TERM
cp .env.example "$LUCID_ENV_FILE"
# Explicit model endpoints go to an unpublished, local fixture on the project network.
sed 's@http://host.docker.internal:11434/v1@http://fixture:8080/v1@g' \
    "$LUCID_ENV_FILE" > "$fixture_dir/models.env"
mv "$fixture_dir/models.env" "$LUCID_ENV_FILE"
cat > "$fixture_dir/override.yml" <<EOF
services:
  postgres:
    environment:
      POSTGRES_DB: lucid_d1_test
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U lucid -d lucid_d1_test"]
    ports: !reset []
  migrate:
    image: $LUCID_D1_IMAGE
    environment:
      DATABASE_URL: postgresql+psycopg://lucid:lucid@postgres:5432/lucid_d1_test
  api:
    image: $LUCID_D1_IMAGE
    command: ["/app/.venv/bin/python", "/fixture.py", "api"]
    volumes:
      - $repo_dir/scripts/docker/deployment_fixture.py:/fixture.py:ro
    environment:
      DATABASE_URL: postgresql+psycopg://lucid:lucid@postgres:5432/lucid_d1_test
    ports: !reset []
  worker:
    image: $LUCID_D1_IMAGE
    command: ["/app/.venv/bin/python", "/fixture.py", "worker"]
    volumes:
      - $repo_dir/scripts/docker/deployment_fixture.py:/fixture.py:ro
    environment:
      DATABASE_URL: postgresql+psycopg://lucid:lucid@postgres:5432/lucid_d1_test
  fixture:
    image: $LUCID_D1_IMAGE
    command: ["/app/.venv/bin/python", "/fixture.py", "serve"]
    volumes:
      - $repo_dir/scripts/docker/deployment_fixture.py:/fixture.py:ro
EOF
printf 'Disposable Compose project: %s; database: lucid_d1_test; no published ports.\n' "$COMPOSE_PROJECT_NAME"
scripts/docker/setup.sh
cp "$LUCID_ENV_FILE" "$fixture_dir/original.env"
docker compose up -d --no-build postgres fixture api
docker compose exec -T api /app/.venv/bin/python - create < scripts/docker/deployment_fixture.py
docker compose up -d --no-build worker
docker compose exec -T worker /app/.venv/bin/python - use < scripts/docker/deployment_fixture.py
docker compose exec -T worker /app/.venv/bin/python - wrong-key < scripts/docker/deployment_fixture.py
docker compose exec -T api /app/.venv/bin/python scripts/docker/check_config.py --models
scripts/docker/setup.sh
cmp "$LUCID_ENV_FILE" "$fixture_dir/original.env"
docker compose restart api worker
# Wait for actual restarted HTTP service, without creating a second connector.
docker compose exec -T api /app/.venv/bin/python - <<'PY'
import time
import httpx
for _ in range(60):
    try:
        if httpx.get("http://127.0.0.1:8000/api/bootstrap", timeout=2).is_success:
            break
    except httpx.HTTPError:
        pass
    time.sleep(1)
else:
    raise SystemExit("API restart did not complete")
PY
docker compose exec -T worker /app/.venv/bin/python - use < scripts/docker/deployment_fixture.py
if docker compose run --rm --no-deps -e LUCID_ENCRYPTION_KEY=invalid-fixture-key worker \
    > "$fixture_dir/invalid.log" 2>&1; then
    echo 'FAIL: malformed key unexpectedly started worker.' >&2
    exit 1
fi
# Do not print logs: assertions inspect only the expected sanitized error.
if ! grep -q 'not a valid Fernet key' "$fixture_dir/invalid.log"; then
    echo 'FAIL: malformed key did not produce the expected configuration error.' >&2
    exit 1
fi
# Offline models do not prevent startup, but the opt-in diagnostic must fail usefully.
if docker compose run --rm --no-deps -e EMBEDDING_BASE_URL=http://127.0.0.1:9/v1 api \
    /app/.venv/bin/python scripts/docker/check_config.py --models > "$fixture_dir/models.log" 2>&1; then
    echo 'FAIL: unreachable model unexpectedly passed.' >&2
    exit 1
fi
if ! grep -q 'EMBEDDING model endpoint unavailable' "$fixture_dir/models.log"; then
    echo 'FAIL: unreachable model did not produce the expected configuration error.' >&2
    exit 1
fi
if docker compose run --rm --no-deps -e EMBEDDING_MODEL=absent-fixture-model api \
    /app/.venv/bin/python scripts/docker/check_config.py --models > "$fixture_dir/missing.log" 2>&1; then
    echo 'FAIL: missing model unexpectedly passed.' >&2
    exit 1
fi
if ! grep -q 'EMBEDDING model is missing' "$fixture_dir/missing.log"; then
    echo 'FAIL: missing model did not produce the expected configuration error.' >&2
    exit 1
fi
echo 'PASS: fresh API/worker credential use, repeated setup, restart persistence, wrong/malformed keys, and unavailable/missing models.'
