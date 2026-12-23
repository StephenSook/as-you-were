#!/usr/bin/env bash
# Rules for the commits themselves.
set -euo pipefail
cd "${1:-$(dirname "${BASH_SOURCE[0]}")/../..}"
bad=0
fault() { echo "$1"; bad=1; }

[ "$(git rev-parse --is-shallow-repository)" = false ] || { echo 'a shallow clone hides commits'; exit 1; }

# A pull request is checked out as a merge that GitHub made up. That one is not ours.
tip=${COMMIT:-HEAD}
mapfile -t commits < <(git rev-list --no-merges "$tip")
[ "${#commits[@]}" -ge 1 ] || { echo 'no commit seen'; exit 1; }

trailers=$(git log "$tip" --format=%B | grep -ciE '^(co-authored-by|generated (with|by))' || true)
[ "$trailers" = 0 ] || fault "$trailers co-author or tool trailer lines"

addresses=$(git log --no-merges --format=%ae "$tip" | sort -u)
[ "$(wc -l <<< "$addresses")" = 1 ] || fault 'more than one author address'
grep -qvE '@users\.noreply\.github\.com$' <<< "$addresses" && fault 'an author address that is not the noreply one'

while read -r length id; do
  [ "$length" -le 100 ] || fault "$id has a subject of $length characters"
done < <(git log --no-merges --format='%h %s' "$tip" | awk '{ id = $1; sub(/^[^ ]+ /, ""); print length($0), id }')

for id in "${commits[@]}"; do
  if git rev-parse -q --verify "$id^" > /dev/null && git diff --quiet "$id^" "$id"; then
    fault "empty commit $id"
  fi
done

echo "history: ${#commits[@]} commits"
exit "$bad"
