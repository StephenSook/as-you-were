#!/usr/bin/env bash
# The tests of what the cluster has written down of a worker's memory, thirty times on this commit, and with each of four old ways put
# back. .github/workflows/measure.yml starts it.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
bad=0 out=$(mktemp)
tests() { (cd virtax && cargo test --locked -p virtax-worker --bins -- measure:: usage_tests:: > "$out" 2>&1); }
(cd virtax && cargo test --locked -p virtax-worker --bins --no-run --message-format=json > "$out.json")
program=$(jq -r 'select(.executable != null and .profile.test and .target.name == "virtax-worker") | .executable' "$out.json")
for n in $(seq 30); do
  if (cd virtax/worker/bin && "$program" measure:: usage_tests:: > "$out" 2>&1); then echo "$n: $(grep '^test result' "$out")"
  else bad=1; echo "$n: RED"; grep -vE '\.\.\. ok$' "$out" | tail -n 60; fi
done
grep -E '^test .*(region|recorded|own_thread)' "$out"
for old in 1 2 3 4; do
  git checkout -q virtax
  python3 tests/ci/measure_old.py "$old"
  echo "== old way $old"; git diff --stat | tail -n 1
  if tests; then echo 'NO TEST FAILS'; bad=1; fi
  grep -E '^test .* FAILED|^test result|^error(\[|: could)' "$out"
  grep -A3 "^thread '" "$out" | cut -c1-400
done
git checkout -q virtax
(cd virtax && cargo clippy --locked -p virtax-worker --all-targets -- -D warnings > "$out" 2>&1) || { bad=1; tail -n 60 "$out"; }
(cd virtax && cargo fmt --check -p virtax-worker > "$out" 2>&1) || { bad=1; head -n 60 "$out"; }
exit "$bad"
