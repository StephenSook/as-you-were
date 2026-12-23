#!/usr/bin/env bash
# Proves that virtax came in unchanged: the folder virtax/ at our import commit against the
# same version in virtax's own repository, by path, mode and content. It looks at the import
# commit for ever, so what we change later does not matter here.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

origin=https://github.com/boxd-sh/virtax
version=v0.1.18
theirs=0f4ed9dccf6d9d2bd8edb43688d1fee419f07a7d
planned=2395
note=docs/VIRTAX-IMPORT.md

# shellcheck disable=SC2016 # the backticks are part of the page
ours=$(grep -oE '^Import commit: `[0-9a-f]{40}`' "$note" 2>/dev/null | grep -oE '[0-9a-f]{40}' || true)
[ -n "$ours" ] || { echo "$note names no import commit"; exit 1; }
git merge-base --is-ancestor "$ours" HEAD || { echo "$ours is not in this history"; exit 1; }

# A repository of its own: fetching a part into ours would make ours a shallow one.
dir=$(mktemp -d)
git init -q --bare "$dir/theirs"
git -C "$dir/theirs" fetch -q --depth 1 --filter=blob:none "$origin" "$theirs"
git -C "$dir/theirs" ls-tree -r "$theirs" > "$dir/theirs.txt"
git ls-tree -r "$ours:virtax" > "$dir/ours.txt"

count=$(wc -l < "$dir/theirs.txt")
[ "$count" = "$planned" ] || { echo "virtax $version has $count files, not $planned"; exit 1; }
rc=0
diff "$dir/theirs.txt" "$dir/ours.txt" > "$dir/diff.txt" || rc=$?
[ "$rc" = 0 ] || [ "$rc" = 1 ] || { echo "diff could not compare the two lists (exit $rc)"; exit 1; }
different=$(grep -c '^[<>]' "$dir/diff.txt" || true)
echo "virtax $version: $count files, $different different"
[ "$different" = 0 ]
