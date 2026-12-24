#!/usr/bin/env bash
# Proves that virtax came in unchanged: the folder virtax/ at our import commit against the
# same version in virtax's own repository, by path, mode and content. It looks at the import
# commit for ever, so what we change later does not matter here.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

origin=https://github.com/boxd-sh/virtax
version=v0.1.20
theirs=29f53836edd998a25ee6ca6dd8ad66c9b3f6311c
planned=2501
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

# The earlier imports. The search for private words before a push leaves their folder virtax/ out, so each
# has to be the release that it names, file for file, and nothing else: no commit of ours gets on the list.
line=$(grep -E '^Earlier import commits:' "$note" || true)
[ -n "$line" ] || exit 0
# shellcheck disable=SC2016 # the backticks are part of the page
entry='`[0-9a-f]{40}` \(v[0-9]+\.[0-9]+\.[0-9]+\)'
{ [ "$(grep -c . <<< "$line")" = 1 ] && grep -qE "^Earlier import commits: $entry(, $entry)*\.?[[:space:]]*$" <<< "$line"; } ||
  { echo "$note: the line of earlier import commits is not a list of commits with their releases"; exit 1; }
while read -r commit tag; do
  git merge-base --is-ancestor "$commit" HEAD || { echo "$commit is not in this history"; exit 1; }
  [ "$(git rev-list --parents -n 1 "$commit" | wc -w)" -le 2 ] || { echo "$commit is a merge, so it is no import"; exit 1; }
  outside=$(git diff-tree --no-commit-id --name-only -r --root "$commit" | grep -vc '^virtax/' || true)
  [ "$outside" = 0 ] || { echo "$commit changes files outside virtax/, so it is no import"; exit 1; }
  # The tag, and what it points to where the tag is one of its own: that line comes last.
  release=$(git ls-remote "$origin" "refs/tags/$tag" "refs/tags/$tag^{}" < /dev/null | tail -n 1 | cut -f 1)
  [ -n "$release" ] || { echo "virtax has no tag $tag"; exit 1; }
  git -C "$dir/theirs" fetch -q --depth 1 --filter=blob:none "$origin" "$release" < /dev/null
  git -C "$dir/theirs" ls-tree -r "$release" > "$dir/theirs.txt"
  git ls-tree -r "$commit:virtax" > "$dir/ours.txt"
  [ -s "$dir/theirs.txt" ] || { echo "virtax $tag has no file"; exit 1; }
  rc=0
  diff "$dir/theirs.txt" "$dir/ours.txt" > "$dir/diff.txt" || rc=$?
  [ "$rc" = 0 ] || [ "$rc" = 1 ] || { echo "diff could not compare the two lists (exit $rc)"; exit 1; }
  different=$(grep -c '^[<>]' "$dir/diff.txt" || true)
  [ "$different" = 0 ] || { echo "$commit is not virtax $tag: $different different"; exit 1; }
  echo "virtax $tag: the earlier import ${commit:0:9} is theirs, $(wc -l < "$dir/theirs.txt") files"
done < <(grep -oE "$entry" <<< "$line" | tr -d '`()')
