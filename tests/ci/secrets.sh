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
# It counts only commits with a line of text that it can read, so not a new file mode, a new name, a deleted file or a picture.
text=$(git log --all -m --diff-filter=d --numstat --format='commit %H' |
  awk '$1 == "commit" { commit = $2; next } $1 + $2 > 0 { print commit }' | sort -u | wc -l)
[ "$text" -gt 0 ] && [ "$seen" -ge "$text" ] || { echo "gitleaks saw $seen of $text commits with text"; exit 1; }
echo "secrets: $seen commits read, $(($(git rev-list --all --count) - text)) have no text"
