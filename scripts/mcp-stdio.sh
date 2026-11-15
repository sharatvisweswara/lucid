#!/bin/sh
# Install beside release.env, operator.env and compose.yaml in the D3 bundle.
# stdout belongs to MCP; never source dotenv files or start the deployment here.
set -eu

fail() {
    echo "Hermione MCP: $*" >&2
    exit 64
}

[ "$#" -eq 0 ] || fail 'this launcher takes no arguments.'
bundle_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)

for filename in release.env operator.env compose.yaml; do
    [ -f "$bundle_dir/$filename" ] && [ -r "$bundle_dir/$filename" ] ||
        fail "missing or unreadable $filename beside the launcher."
done

# Pin the install's project even if the SSH environment has COMPOSE_PROJECT_NAME.
# The generated release format uses exactly one unquoted HERMIONE_PROJECT line.
project=
project_found=false
while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in
        HERMIONE_PROJECT=*)
            [ "$project_found" = false ] || fail 'duplicate HERMIONE_PROJECT in release.env.'
            project=${line#HERMIONE_PROJECT=}
            project_found=true
            ;;
    esac
done < "$bundle_dir/release.env"
case "$project" in
    ''|[!a-z0-9]*|*[!a-z0-9_-]*)
        fail 'release.env needs one literal HERMIONE_PROJECT=[a-z0-9][a-z0-9_-]*.'
        ;;
esac

exec docker compose \
    --project-directory "$bundle_dir" \
    --env-file "$bundle_dir/release.env" \
    --env-file "$bundle_dir/operator.env" \
    --file "$bundle_dir/compose.yaml" \
    --project-name "$project" \
    exec -T --interactive api /app/.venv/bin/hermione-mcp
