#!/usr/bin/env bash
# Format, lints and tests for our own Rust, and lints for every crate of virtax that we changed (their
# tests run in suite.sh). changed.py finds both. virtax is always format-checked.
# Tests of ours that are marked as ignored do not run here and must say why they are.
set -euo pipefail
lib=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "${1:-$lib/../..}"
repo=$PWD
stop() { echo "$1"; exit 1; }

python=$(command -v python3 || command -v python)
found=$("$python" "$lib/changed.py") || stop "$found"

channel=$(sed -n 's/^channel *= *"\(.*\)"/\1/p' virtax/rust-toolchain.toml)
[ -n "$channel" ] || stop 'virtax/rust-toolchain.toml names no channel'
# A folder with no toolchain file of its own or above it is built with virtax's Rust.
toolchain() {
  local dir=$PWD
  while [ "$dir" != "$repo" ] && [ "$dir" != / ]; do
    if [ -f "$dir/rust-toolchain.toml" ] || [ -f "$dir/rust-toolchain" ]; then return; fi
    dir=$(dirname "$dir")
  done
  export RUSTUP_TOOLCHAIN=$channel
}

log=$(mktemp)
run_tests() { # run_tests <cargo test arguments...>: the tests of a workspace of ours
  local bare
  cargo test --locked "$@" 2>&1 | tee -a "$log" || stop "tests failed in $PWD"
  bare=$(grep -E '^test .* \.\.\. ignored$' "$log" || true)
  [ -z "$bare" ] || stop "$bare"$'\n''^ tests of ours that are ignored without a reason'
}
check() { # check <ours|virtax> <workspace> <package arguments...>
  local whose=$1 where=$2
  shift 2
  (
    cd "$where"
    toolchain
    # Our workspaces build into one folder, so that a library that several of them use is built once.
    if [ "$whose" = ours ]; then export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-$repo/target}; fi
    echo "== $where: $(rustc --version), $(cargo clippy --version)"
    if [[ $where == *ebpf* ]]; then
      cargo fmt --all --check || stop "not formatted: $where"
      cargo clippy --release --locked -- -D warnings || stop "clippy refuses $where"
    else
      [ "$whose" = virtax ] || cargo fmt --all --check || stop "not formatted: $where"
      cargo clippy --locked "$@" --all-targets -- -D warnings || stop "clippy refuses $where"
      if [ "$whose" = ours ]; then run_tests "$@"; fi
    fi
  )
}

(cd virtax && RUSTUP_TOOLCHAIN=$channel cargo fmt --all --check) || stop 'not formatted: virtax'
formatted=$(cd virtax && RUSTUP_TOOLCHAIN=$channel cargo metadata --no-deps --format-version 1 | "$python" -c 'import json, sys; print(len(json.load(sys.stdin)["packages"]))')
[ "$formatted" -ge 1 ] || stop 'no crate of virtax was format-checked'

ours=0
can_test=0
declare -A theirs=()
while IFS=$'\t' read -r kind where name has_tests _; do
  case $kind in
    ours)
      if [ "$has_tests" = 1 ]; then can_test=$((can_test + 1)); fi
      ours=$((ours + 1))
      check ours "$where" --workspace || exit 1
      ;;
    virtax) theirs[$where]="${theirs[$where]:-} --package $name" ;;
  esac
done <<< "$found"
changed=0
for where in "${!theirs[@]}"; do
  read -r -a packages <<< "${theirs[$where]}"
  changed=$((changed + ${#packages[@]} / 2))
  check virtax "$where" "${packages[@]}" || exit 1
done

passed=$(sed -n 's/^test result: ok\. \([0-9]*\) passed.*/\1/p' "$log" | awk '{ n += $1 } END { print n + 0 }')
ignored=$(grep -cE '^test .* \.\.\. ignored' "$log" || true)
if [ "$ignored" -gt 0 ]; then
  echo 'ignored, so not run here:'
  grep -E '^test .* \.\.\. ignored' "$log"
fi
# An eBPF program has no tests, so a change to one alone is not asked for a test that passed.
if [ "$can_test" -gt 0 ] && [ "$passed" = 0 ]; then
  stop 'no test passed in what was checked'
fi
echo "rust: virtax formatted ($formatted crates), $ours workspaces of ours, $changed changed crates of virtax, $passed tests passed, $ignored ignored"
