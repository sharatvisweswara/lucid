#!/bin/sh
# First-install regression: pull must not need operator.env, a key or a DB password.
# Stub Docker so no registry login/pull or local daemon mutation is required.
set -eu
umask 077
repo=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
fixture=$(mktemp -d "${TMPDIR:-/tmp}/hermione-cold-install.XXXXXX")
trap 'rm -rf "$fixture"' EXIT HUP INT TERM
mkdir "$fixture/bin"
cp "$repo/deploy/hermione" "$fixture/hermione"
cat > "$fixture/bin/docker" <<'STUB'
#!/bin/sh
[ "$#" = 4 ] && [ "$1" = pull ] && [ "$2" = --platform ] || exit 97
printf '%s\n' "$*" >> "$PULL_LOG"
STUB
chmod +x "$fixture/bin/docker"
export PULL_LOG="$fixture/pulls.log"
export PATH="$fixture/bin:$PATH"
# Reuse genuine upstream immutable references as inert parser fixtures.
image=pgvector/pgvector@sha256:b513c48566e4777cd3370451400000c78eda6a08131d68f4c31d4a76f27bd8fd
cat > "$fixture/release.env" <<ENV
HERMIONE_PLATFORM=linux/arm64
HERMIONE_BACKEND_IMAGE=$image
HERMIONE_WEB_IMAGE=$image
HERMIONE_POSTGRES_IMAGE=$image
ENV
"$fixture/hermione" pull
[ ! -e "$fixture/operator.env" ]
[ "$(wc -l < "$PULL_LOG" | tr -d ' ')" = 3 ]
[ "$(sort -u "$PULL_LOG")" = "pull --platform linux/arm64 $image" ]
cp "$fixture/release.env" "$fixture/good.env"
# A late invalid reference must be rejected BEFORE pulling even a valid earlier one.
sed 's/^HERMIONE_POSTGRES_IMAGE=.*/HERMIONE_POSTGRES_IMAGE=mutable:latest/' "$fixture/good.env" > "$fixture/release.env"
if "$fixture/hermione" pull > "$fixture/error.log" 2>&1; then exit 1; fi
[ "$(wc -l < "$PULL_LOG" | tr -d ' ')" = 3 ]
sed 's@linux/arm64@linux/unknown@' "$fixture/good.env" > "$fixture/release.env"
if "$fixture/hermione" pull > "$fixture/error.log" 2>&1; then exit 1; fi
[ "$(wc -l < "$PULL_LOG" | tr -d ' ')" = 3 ]
printf 'PASS: cold install pull without operator.env/password/key; all images validated before pulls; invalid architecture/mutable image refused.\n'
