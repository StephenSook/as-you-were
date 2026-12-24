#!/usr/bin/env bash
# upstream.sh [root of the repository]: puts what we changed in virtax onto virtax's newest release and says
# which files do not fit. It is information: no merge waits for it.
#   exit 0   every file we changed goes onto the newest release by itself
#   exit 1   some do not, and they are named
#   exit 2   it could not be worked out
# AYW_UPSTREAM names another copy of virtax's repository (the self-test).
set -euo pipefail
cd "${1:-$(dirname "${BASH_SOURCE[0]}")/../..}"
stop() { echo "upstream: $1"; exit 2; }
origin=${AYW_UPSTREAM:-https://github.com/boxd-sh/virtax}
# shellcheck disable=SC2016 # the backticks are part of the page
import=$(sed -n 's/^Import commit: `\([0-9a-f]\{40\}\)`.*/\1/p' docs/VIRTAX-IMPORT.md)
[ -n "$import" ] || stop 'docs/VIRTAX-IMPORT.md names no import commit'
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# Their releases are the tags v1.2.3; an annotated tag is listed once more with ^{}, which is the commit.
tags=$(git ls-remote --tags --sort=v:refname "$origin" 'v*') || stop "cannot read the releases of $origin"
newest=$(sed -n 's#.*refs/tags/\(v[0-9][0-9.]*\)\(\^{}\)\{0,1\}$#\1#p' <<< "$tags" | tail -n 1)
[ -n "$newest" ] || stop "no release found in $origin"
git init -q "$work/theirs"
git -C "$work/theirs" fetch -q --depth 1 "$origin" "refs/tags/$newest" || stop "cannot fetch $newest"

changed=$(git diff --no-renames --name-only "$import" HEAD -- virtax) || stop 'cannot compare with the import commit'
if [ -z "$changed" ]; then
  echo "upstream: we changed no file of virtax, so $newest costs nothing"
  exit 0
fi
count=0 bad=()
while IFS= read -r path; do
  file=${path#virtax/}
  count=$((count + 1))
  : > "$work/base"
  : > "$work/ours"
  : > "$work/new"
  had=0 have=0 has=0
  if git cat-file -e "$import:$path" 2> /dev/null; then had=1; git show "$import:$path" > "$work/base"; fi
  if git cat-file -e "HEAD:$path" 2> /dev/null; then have=1; git show "HEAD:$path" > "$work/ours"; fi
  if git -C "$work/theirs" cat-file -e "FETCH_HEAD:$file" 2> /dev/null; then has=1; git -C "$work/theirs" show "FETCH_HEAD:$file" > "$work/new"; fi
  if cmp -s "$work/ours" "$work/new" && [ "$have" = "$has" ]; then continue; fi
  if [ "$had" = 1 ] && [ "$has" = 0 ]; then
    bad+=("$path: $newest no longer has this file")
  elif [ "$had" = 0 ] && [ "$has" = 1 ]; then
    bad+=("$path: $newest has a file of its own by this name")
  elif [ "$have" = 0 ]; then
    cmp -s "$work/base" "$work/new" || bad+=("$path: we removed it, and $newest changed it")
  elif [ "$had" = 1 ]; then
    rc=0
    git merge-file -q -p "$work/ours" "$work/base" "$work/new" > /dev/null || rc=$?
    # merge-file ends with the number of places that do not fit; 255 means that it failed.
    [ "$rc" -lt 128 ] || bad+=("$path: cannot be merged (a file that is no text?)")
    if [ "$rc" -gt 0 ] && [ "$rc" -lt 128 ]; then bad+=("$path: $rc places do not fit"); fi
  fi
done <<< "$changed"

echo "upstream: $count files of virtax changed by us, ${#bad[@]} do not fit $newest by themselves"
[ ${#bad[@]} = 0 ] || { printf 'upstream: %s\n' "${bad[@]}"; exit 1; }
