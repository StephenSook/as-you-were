#!/usr/bin/env bash
# What a reader of the repository must find: every build has its dependencies pinned by a lock
# file, and the front page says what is new and where the limits are.
set -euo pipefail
cd "${1:-$(dirname "${BASH_SOURCE[0]}")/../..}"
bad=0
fault() { echo "$1"; bad=1; }

mapfile -t known < <(git ls-files --cached --others --exclude-standard)
tracked() { printf '%s\n' "${known[@]}" | grep -qxF -- "$1"; }

locked() { # locked <manifest> <lock file names...>: one of them in its folder or above
  local manifest=$1 dir lock
  shift
  dir=$(dirname "$manifest")
  while :; do
    for lock in "$@"; do
      if tracked "${dir#./}/$lock" || { [ "$dir" = . ] && tracked "$lock"; }; then return 0; fi
    done
    [ "$dir" != . ] || return 1
    dir=$(dirname "$dir")
  done
}

seen=0
while read -r manifest; do
  [ -f "$manifest" ] || continue
  case $manifest in
    *Cargo.toml) locks=(Cargo.lock) ;;
    *pyproject.toml) locks=(uv.lock) ;;
    *package.json) locks=(package-lock.json bun.lock pnpm-lock.yaml) ;;
    *go.mod)
      grep -q '^require' "$manifest" || continue
      locks=(go.sum)
      ;;
  esac
  seen=$((seen + 1))
  locked "$manifest" "${locks[@]}" || fault "$manifest has no lock file"
done < <(
  # Of virtax the builds we run; all of ours, wherever it is.
  printf '%s\n' virtax/Cargo.toml virtax/worker/ebpf/Cargo.toml virtax/ingress/ebpf/Cargo.toml
  printf '%s\n' "${known[@]}" | grep -v '^virtax/' | grep -E '(^|/)(Cargo\.toml|pyproject\.toml|package\.json|go\.mod)$' || true
)
[ "$seen" -ge 1 ] || { echo 'no build file seen, the check would prove nothing'; exit 1; }

for heading in 'What is new' 'Limits'; do
  # The heading, and at least one line of text before the next one.
  lines=$(awk -v want="## $heading" '/^## / { inside = ($0 == want); next } inside && NF { n++ } END { print n + 0 }' README.md)
  [ "$lines" -ge 1 ] || fault "README.md has no section \"$heading\" with text in it"
done

echo "papers: $seen build files, README sections read"
exit "$bad"
