#!/usr/bin/env bash
# Does each patch of docs/hooks fit virtax as its makers published it? Nothing is built, and no file here is touched.
#
#   apply.sh [commit]     virtax 0.1.19 as it was imported (docs/VIRTAX-IMPORT.md), or another commit that has the folder virtax
#
# Exit code: 0 each one fits, 1 one does not.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
base=${1:-$(grep '^Import commit: ' docs/VIRTAX-IMPORT.md | grep -oE '[0-9a-f]{40}')}
base=$(git rev-parse --verify "$base^{commit}")
patches=(docs/hooks/*.patch)
[ "${#patches[@]}" = 2 ] || { echo "there are ${#patches[@]} patches, not 2"; exit 1; }
own=$(mktemp -d)
trap 'rm -r -- "$own"' EXIT
export GIT_INDEX_FILE=$own/index
code=0
for patch in "${patches[@]}"; do
  git read-tree "$base"
  if git apply --cached "$patch"; then
    git diff --cached --numstat "$base" | awk -v name="$patch" -v base="${base:0:9}" '
      { kind = $3 ~ /\/tests\/|tests\.rs$/ ? "tests" : $3 ~ /\.md$/ ? "text" : "code"; plus[kind] += $1; minus += $2 }
      END { print name ": fits " base ", +" plus["code"] + 0 " code, +" plus["tests"] + 0 " tests, +" plus["text"] + 0 " text, -" minus + 0 }'
  else
    echo "$patch: does not fit ${base:0:9}"
    code=1
  fi
done
exit "$code"
