#!/bin/sh
# Developer-only offline fixture check, using prebuilt local images; never build/pull.
set -eu
umask 077
: "${LUCID_BUNDLE_TEST_BACKEND:?Select an already local backend image}"
: "${LUCID_BUNDLE_TEST_WEB:?Select an already local web image}"
docker image inspect "$LUCID_BUNDLE_TEST_BACKEND" "$LUCID_BUNDLE_TEST_WEB" >/dev/null
repo=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
fixture=$(mktemp -d "${TMPDIR:-/tmp}/lucid-bundle.XXXXXX")
project="lucid-bundle-$(date +%s)-$$"
platform=$(docker image inspect "$LUCID_BUNDLE_TEST_BACKEND" --format '{{.Os}}/{{.Architecture}}')
postgres_image=pgvector/pgvector@sha256:b513c48566e4777cd3370451400000c78eda6a08131d68f4c31d4a76f27bd8fd
docker image inspect "$postgres_image" >/dev/null
cp "$repo"/deploy/compose.yaml "$repo"/deploy/lucid "$repo"/deploy/provision.py "$repo"/deploy/operator.env.example "$fixture/"
# All fixture databases are explicitly test-named, even in disposable volumes.
sed -e 's@postgres:5432/lucid@postgres:5432/lucid_bundle_test@g' \
    -e 's@POSTGRES_DB: lucid$@POSTGRES_DB: lucid_bundle_test@' \
    -e 's@-d lucid]@-d lucid_bundle_test]@' \
    "$repo/deploy/compose.yaml" > "$fixture/base.yaml"
cat > "$fixture/release.env" <<ENV
LUCID_PROJECT=$project
LUCID_PLATFORM=$platform
LUCID_BACKEND_IMAGE=$LUCID_BUNDLE_TEST_BACKEND
LUCID_WEB_IMAGE=$LUCID_BUNDLE_TEST_WEB
LUCID_POSTGRES_IMAGE=$postgres_image
LUCID_API_PORT=0
LUCID_WEB_PORT=0
ENV
cd "$fixture"
compose() { docker compose --env-file release.env --env-file operator.env -f compose.yaml "$@"; }
cleanup() {
    compose down --volumes --remove-orphans >/dev/null 2>&1 || true
    rm -rf "$fixture"
}
trap cleanup EXIT HUP INT TERM
check_backup() {
    : "${LUCID_BUNDLE_TEST_BACKUP_SCRIPT:?Select the unchanged integrated D4 script}"
    for service in api worker; do
        [ -n "$(compose ps --status running -q "$service")" ]
    done
    COMPOSE_ENV_FILES="$PWD/release.env,$PWD/operator.env" \
      python3 "$LUCID_BUNDLE_TEST_BACKUP_SCRIPT" backup --project "$project" \
      --compose-file "$PWD/compose.yaml" --env "$PWD/operator.env" --database lucid_bundle_test \
      --image "$LUCID_BUNDLE_TEST_BACKEND" --archive "$fixture/library-backup.tar"
    # Validate the private archive without extracting or printing its secrets.
    python3 - <<'PY_BACKUP'
import hashlib, json, stat, tarfile
from pathlib import Path
archive = Path('library-backup.tar')
assert stat.S_IMODE(archive.stat().st_mode) == 0o600
with tarfile.open(archive) as source:
    members = {m.name: source.extractfile(m).read() for m in source.getmembers()}
manifest = json.loads(members['manifest.json'])
for name, expected in manifest['checksums'].items():
    assert hashlib.sha256(members[name]).hexdigest() == expected
assert members['operator.env'] == Path('operator.env').read_bytes()
line = next(v for v in members['operator.env'].decode().splitlines() if v.startswith('CORS_ORIGINS='))
assert 'http://127.0.0.1:4173' in json.loads(line.split('=', 1)[1])
assert members['database.dump']
print('PASS: private backup payload checksums and explicit JSON CORS retained.')
PY_BACKUP
    # Backup must resume the original source services and retain decryptability.
    for service in api worker; do
        [ -n "$(compose ps --status running -q "$service")" ]
    done
    compose exec -T api /app/.venv/bin/python - <<'PY_RESUME'
import time
import httpx
for _ in range(30):
    try:
        if httpx.get('http://127.0.0.1:8000/api/bootstrap', timeout=2).is_success:
            break
    except httpx.HTTPError:
        pass
    time.sleep(1)
else:
    raise SystemExit('API did not resume after backup')
PY_RESUME
    compose exec -T worker /app/.venv/bin/python - use < "$repo/scripts/docker/deployment_fixture.py"
    printf 'PASS: %s (%s): unchanged D4 backup under COMPOSE_ENV_FILES, JSON CORS, source API/worker resume and credential decryptability.\n' "$project" "$platform"
}
cat > fixture.yaml <<ENV
services:
  api:
    command: [/app/.venv/bin/python, /fixture.py, api]
    volumes:
      - $repo/scripts/docker/deployment_fixture.py:/fixture.py:ro
  worker:
    command: [/app/.venv/bin/python, /fixture.py, worker]
    volumes:
      - $repo/scripts/docker/deployment_fixture.py:/fixture.py:ro
  fixture:
    image: $LUCID_BUNDLE_TEST_BACKEND
    pull_policy: never
    command: [/app/.venv/bin/python, /fixture.py, serve]
    volumes:
      - $repo/scripts/docker/deployment_fixture.py:/fixture.py:ro
ENV
# Give the release launcher and backup tool the same isolated fixture model.
# Compose merges the fixture-only overrides before importing its services.
cat > compose.yaml <<'YAML'
name: ${LUCID_PROJECT:?}
include:
  - path: [base.yaml, fixture.yaml]
YAML
./lucid setup
sed 's@http://host.docker.internal:11434/v1@http://fixture:8080/v1@g' operator.env > models.env
mv models.env operator.env
cp operator.env original.env
./lucid setup
cmp operator.env original.env
./lucid config
# Inspect resolved topology privately; never print its secret environment.
compose config --format json > resolved.json
python3 - <<'PY'
import json, stat
from pathlib import Path
c = json.loads(Path('resolved.json').read_text())
s = c['services']
assert all('build' not in v for v in s.values())
for name in ('postgres', 'worker', 'migrate', 'fixture'):
    assert not s[name].get('ports'), name
for name in ('api', 'web'):
    assert all(p['host_ip'] == '127.0.0.1' for p in s[name]['ports']), name
assert 'env_file' not in s['web']
assert not s['web'].get('environment')
for name in ('api','worker','migrate'):
    assert s[name]['environment']['LUCID_PLAID_ENVIRONMENT'] == 'sandbox'
    assert s[name]['environment']['LUCID_PLAID_SECRET'] == ''
    assert s[name]['environment']['HF_HOME'] == '/var/cache/lucid/huggingface'
    assert s[name]['environment']['DOCLING_CACHE_DIR'] == '/var/cache/lucid/docling'
assert s['api']['depends_on']['migrate']['condition'] == 'service_completed_successfully'
assert stat.S_IMODE(Path('operator.env').stat().st_mode) == 0o600
PY
compose up -d --no-build --pull never fixture
./lucid start
compose exec -T api /app/.venv/bin/python - create < "$repo/scripts/docker/deployment_fixture.py"
compose exec -T worker /app/.venv/bin/python - use < "$repo/scripts/docker/deployment_fixture.py"
if [ "${LUCID_BUNDLE_TEST_BACKUP_ONLY:-0}" = 1 ]; then
    check_backup
    exit 0
fi
./lucid check-models
# Actual D2 report; fixture lists models without running paid/cloud inference.
compose exec -T api /app/.venv/bin/python - <<'PY'
import time
import httpx
for _ in range(30):
    r=httpx.get('http://127.0.0.1:8000/api/health/ready',timeout=8)
    if r.status_code == 200 and r.json()['ready']:
        break
    time.sleep(1)
else:
    raise SystemExit('D2 readiness did not become ready with the local fixture')
assert httpx.get('http://127.0.0.1:8000/api/health/live').json() == {'status':'alive'}
print('PASS: real D2 liveness and readiness using fixture model listings.')
PY
# Check host bindings and actual served SPA from dynamically assigned loopback ports.
api_address=$(compose port api 8000)
web_address=$(compose port web 4173)
case "$api_address:$web_address" in 127.0.0.1:*:127.0.0.1:*) ;; *) echo 'Unexpected non-loopback binding' >&2; exit 1 ;; esac
curl --fail --silent "http://$api_address/api/bootstrap" >/dev/null
curl --fail --silent "http://$web_address/library" > page.html
grep -q '<div id="root"' page.html
# shellcheck disable=SC2016 # Expand cache paths inside the worker container.
compose exec -T worker sh -c 'echo fixture-parser-cache > "$DOCLING_CACHE_DIR-marker"; echo fixture-model-cache > "$HF_HOME-marker"'
./lucid stop
./lucid start
cmp operator.env original.env
compose exec -T worker /app/.venv/bin/python - use < "$repo/scripts/docker/deployment_fixture.py"
# shellcheck disable=SC2016 # Expand cache paths inside the worker container.
compose exec -T worker sh -c 'test "$(cat "$DOCLING_CACHE_DIR-marker")" = fixture-parser-cache; test "$(cat "$HF_HOME-marker")" = fixture-model-cache'
# Optional integration check of the coordinator-owned, unmodified D4 utility.
if [ -n "${LUCID_BUNDLE_TEST_BACKUP_SCRIPT:-}" ]; then
    check_backup
fi
# Force real migration failure AFTER an earlier success; stop applications before it.
cp base.yaml successful.yaml
sed 's@command: \[sh, /app/scripts/docker/migrate.sh\]@command: [sh, -c, "exit 73"]@' successful.yaml > base.yaml
if ./lucid start > failure.log 2>&1; then
    echo 'Failed migration unexpectedly allowed start' >&2
    exit 1
fi
for service in api worker web; do
    [ -z "$(compose ps --status running -q "$service")" ] || { echo "$service running after migration failure" >&2; exit 1; }
done
mv successful.yaml base.yaml
./lucid start
compose exec -T worker /app/.venv/bin/python - use < "$repo/scripts/docker/deployment_fixture.py"
# Check parser libraries respect configured paths without downloading any assets.
compose exec -T worker /app/.venv/bin/python - <<'PY'
from docling.datamodel.settings import settings
from huggingface_hub.constants import HF_HOME
assert str(settings.cache_dir) == '/var/cache/lucid/docling'
assert HF_HOME == '/var/cache/lucid/huggingface'
PY
printf 'PASS: %s (%s): source-free setup, migration failure ordering, loopback HTTP/SPA, fixture D2 readiness, credential/database/key/cache restart persistence; disposable resources removed on exit.\n' "$project" "$platform"
