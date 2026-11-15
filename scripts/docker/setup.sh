#!/bin/sh
# Run from the repository root after building the backend image.
set -eu
umask 077

if [ ! -f docker-compose.yml ] || [ ! -f .env.example ]; then
    echo 'Run scripts/docker/setup.sh from the repository root.' >&2
    exit 1
fi
config_file=${HERMIONE_ENV_FILE:-.env}
if [ ! -e "$config_file" ]; then
    cp .env.example "$config_file"
    chmod 600 "$config_file"
    echo "Created private operator configuration: $config_file"
fi
# Mount the parent directory so the provisioner can atomically replace the file.
# The selected operator file is the same one Compose injects into every backend.
config_file=$(realpath "$config_file")
config_dir=$(dirname "$config_file")
config_name=$(basename "$config_file")
# Explicitly forward an exported key so provisioning detects conflicts instead
# of silently choosing a different key from Compose's env_file.
if [ "${HERMIONE_ENCRYPTION_KEY+x}" = x ]; then
    set -- --env HERMIONE_ENCRYPTION_KEY
else
    set --
fi
docker compose --env-file "$config_file" run --rm --no-deps \
    "$@" \
    --user "$(id -u):$(id -g)" \
    --volume "$config_dir:/operator" \
    --env "HERMIONE_ENV_FILE=/operator/$config_name" \
    migrate /app/.venv/bin/hermione secrets ensure-key --env-file "/operator/$config_name"
echo 'Provisioning complete. Edit model endpoints, then run the explicit model check before ingest.'
