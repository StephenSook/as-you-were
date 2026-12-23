#!/usr/bin/env bash
# The Zig we build with is the one virtax pins, every Zig file is formatted, and the tests in them run.
# A folder of ours with a build.zig is tested by "zig build test"; every other file with tests by "zig test".
set -euo pipefail
cd "${1:-$(dirname "${BASH_SOURCE[0]}")/../..}"
stop() { echo "$1"; exit 1; }

pinned=$(sed -n 's/^zig_version=//p' virtax/setup)
module=$(sed -n 's/^const ZIG_VERSION: &str = "\(.*\)";$/\1/p' virtax/worker/kernel/build.rs)
sum=$(sed -n 's/^ *zig_sha256=//p' virtax/setup | head -n 1)
if [ -z "$pinned" ] || [ -z "$sum" ]; then stop 'virtax/setup pins no Zig'; fi
[ "$pinned" = "$module" ] || stop "virtax/setup pins Zig $pinned, the module's build wants $module"
have=$(zig version)
[ "$have" = "$pinned" ] || stop "the Zig here is $have, pinned is $pinned"
echo "zig $have, pinned archive sha256 $sum"

mapfile -t files < <(git ls-files --cached --others --exclude-standard -- '*.zig' '*.zig.zon')
[ "${#files[@]}" -ge 1 ] || stop 'no Zig file seen, the check would prove nothing'
zig fmt --check "${files[@]}" || stop 'zig fmt: the files above are not formatted'

built=()
for f in "${files[@]}"; do
  case $f in
    virtax/*) ;;
    */build.zig | build.zig) built+=("$(dirname "$f")") ;;
  esac
done
tests=0
count() { # count <command...>: runs it and adds the tests it says have passed
  local out n
  out=$("$@" 2>&1) || { echo "$out"; stop "failed: $*"; }
  echo "$out"
  n=$(grep -oE 'All [0-9]+ tests passed|[0-9]+/[0-9]+ tests passed|^[0-9]+ passed' <<< "$out" | grep -oE '^(All )?[0-9]+' | grep -oE '[0-9]+' | awk '{ s += $1 } END { print s + 0 }')
  tests=$((tests + n))
}
for dir in "${built[@]}"; do
  count zig build --build-file "$dir/build.zig" test --summary all
done
for f in "${files[@]}"; do
  if [[ $f != *.zig ]] || ! grep -qE '^test[ {]' "$f"; then continue; fi
  inside=''
  for dir in "${built[@]}"; do [[ $f == "$dir"/* || $dir == . ]] && inside=1; done
  [ -n "$inside" ] || count zig test "$f"
done
[ "$tests" -ge 1 ] || stop 'no Zig test ran, the check would prove nothing'
echo "zig: ${#files[@]} files formatted, $tests tests passed"
