#!/usr/bin/env bash
# Looks for keys in every commit. gitleaks leaves merge commits out unless it is told to look (-m).
# A run of GitHub for a branch or a pull request reads the history of its own commit: every branch has its
# own run, and one branch's finding must not turn all others red. The run on main, and a run by hand, read
# every branch.
set -euo pipefail
lib=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "${1:-$lib/../..}"
[ "$(git rev-parse --is-shallow-repository)" = false ] || { echo 'a shallow clone hides commits'; exit 1; }

revisions=--all
if [ -n "${GITHUB_REF:-}" ] && [ "$GITHUB_REF" != refs/heads/main ]; then
  revisions=HEAD
  echo 'secrets: read the history of this commit; the run on main reads every branch'
fi

rc=0
out=$(gitleaks git . --no-banner --no-color --redact --log-opts="$revisions -m --text" 2>&1) || rc=$?
echo "$out"
[ "$rc" = 0 ] || { echo 'a secret was found, or gitleaks broke'; exit 1; }

seen=$(grep -oE '[0-9]+ commits scanned' <<< "$out" | grep -oE '^[0-9]+' || echo 0)
# It counts only commits with a line of text that it can read, so not a new file mode, a new name, a deleted file or a picture.
text=$(git log "$revisions" -m --diff-filter=d --numstat --format='commit %H' |
  awk '$1 == "commit" { commit = $2; next } $1 + $2 > 0 { print commit }' | sort -u | wc -l)
[ "$text" -gt 0 ] && [ "$seen" -ge "$text" ] || { echo "gitleaks saw $seen of $text commits with text"; exit 1; }
echo "secrets: $seen commits read, $(($(git rev-list "$revisions" --count) - text)) have no text"

# What holds NUL bytes is read a second time, file by file, without them.
folder=$(mktemp -d)
trap 'rm -rf "$folder"' EXIT
mkdir "$folder/blobs"
python=$(command -v python3 || command -v python)
list=$("$python" "$lib/blobs.py" "$folder/blobs" "$revisions") || { echo 'the files with NUL bytes could not be read'; exit 1; }
count=$(grep -c . <<< "$list" || true)
rc=0
out=$(gitleaks dir "$folder/blobs" --no-banner --no-color --redact --verbose \
  --gitleaks-ignore-path "$folder" 2>&1) || rc=$?
if [ "$rc" != 0 ]; then
  echo "$out"
  grep -oE '[0-9a-f]{40}' <<< "$out" | sort -u | while read -r blob; do grep "^$blob" <<< "$list" || true; done
  echo 'a secret was found in a file with NUL bytes, or gitleaks broke'
  exit 1
fi
[ "$(find "$folder/blobs" -type f | wc -l)" = "$count" ] || { echo 'not every file with NUL bytes was written'; exit 1; }
echo "secrets: $count files with NUL bytes read without them"
