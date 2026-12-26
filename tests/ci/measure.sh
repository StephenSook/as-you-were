#!/usr/bin/env bash
# The tests of virtax/worker/bin/src/measure.rs on three commits, each alone, and with each of four old ways put back.
# .github/workflows/measure.yml starts it.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
file=virtax/worker/bin/src/measure.rs here=$(git rev-parse HEAD) bad=0
plants=$(mktemp) out=$(mktemp)
cp tests/ci/measure_old.py "$plants"
tests() { (cd virtax && cargo test --locked -p virtax-worker --bins measure:: > "$out" 2>&1); }
for commit in 28cdd375a 0bbc2fe1f c05aebf89; do
  git checkout -q --detach "$commit"
  echo "== $(git log -1 --format='%h %s')"
  if tests; then grep '^test result' "$out"; else bad=1; tail -n 40 "$out"; fi
done
for old in 1 2 3 4; do
  git checkout -q "$file"
  python3 "$plants" "$file" "$old"
  echo "== c05aebf89 with old way $old"; git diff --stat | tail -n 1
  if tests; then echo 'NO TEST FAILS'; bad=1; fi
  grep -E '^test .* FAILED|^test result|^error(\[|: could)' "$out"
  [ "$(grep -cE '^test .* FAILED' "$out")" = 1 ] || { echo 'not one test alone'; bad=1; }
done
git checkout -q "$file"; git checkout -q --detach "$here"
exit "$bad"
