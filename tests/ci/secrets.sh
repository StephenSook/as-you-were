#!/usr/bin/env bash
# Looks for keys in every commit. gitleaks leaves merge commits out unless it is told to look (-m).
set -euo pipefail
cd "${1:-$(dirname "${BASH_SOURCE[0]}")/../..}"
[ "$(git rev-parse --is-shallow-repository)" = false ] || { echo 'a shallow clone hides commits'; exit 1; }

rc=0
out=$(gitleaks git . --no-banner --no-color --redact --log-opts='--all -m' 2>&1) || rc=$?
echo "$out"
[ "$rc" = 0 ] || { echo 'a secret was found, or gitleaks broke'; exit 1; }

seen=$(grep -oE '[0-9]+ commits scanned' <<< "$out" | grep -oE '^[0-9]+' || echo 0)
all=$(git rev-list --all --count)
[ "$seen" -ge "$all" ] || { echo "gitleaks saw $seen of $all commits"; exit 1; }
echo "secrets: $seen of $all commits"
