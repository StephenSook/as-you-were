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

# tests/ci/emptied.txt names the commits that lost their change when the history was made anew before it was published:
# each had changed only a wording that the published history has in its later form already. Their subjects stay, so
# that the history keeps its order. No other commit may be empty, and a listed one must still be empty.
mapfile -t emptied < <(grep -oE '^[0-9a-f]{40}' tests/ci/emptied.txt 2> /dev/null || true)
for id in "${commits[@]}"; do
  if git rev-parse -q --verify "$id^" > /dev/null && git diff --quiet "$id^" "$id"; then
    [[ " ${emptied[*]} " == *" $id "* ]] || fault "empty commit $id"
  elif [[ " ${emptied[*]} " == *" $id "* ]]; then
    fault "$id is in tests/ci/emptied.txt and has a change"
  fi
done

echo "history: ${#commits[@]} commits"
exit "$bad"
