#!/usr/bin/env bash
# The tests of the cluster's program "order", shared out between computers. One of the two takes up to nine minutes on four processors, and
# only after a build of three to four, so in one job they came to its limit of fifteen. That test runs eight seeds and judges what all of
# them found together: order_parts.py says how the seeds are shared out all the same.
#   order.sh build <folder>         says run=1 in $GITHUB_OUTPUT when this commit needs these tests, as suite.sh decides it. Then it builds the
#                                   program once, into the folder
#   order.sh part short <folder>    every test of the program but the shared one, and says which ones passed
#   order.sh part seeds-<n> <folder>  each nth seed of the shared test, into <folder>/found
#   order.sh whole <folder>         virtax's own shared test, over what all seeds found. $BUILT, $RESULT, $RUN and $SAID are what the jobs before
#                                   ended with and said. Every test of the program has to have passed exactly once, in a part or here
#   order.sh parts                  names the parts
# "suite.sh part cluster-order" still runs both tests on one computer, with virtax's file as it is.
set -euo pipefail
lib=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$lib/../.."
stop() { echo "suite cluster-order: $1"; exit 1; }
parts=(short seeds-1 seeds-2)
seeds_in=2
package=virtax-cluster
source=virtax/cluster/examples/order.rs
python=$(command -v python3 || command -v python)

job=${1:-}
case $job in
  parts) printf '%s\n' "${parts[@]}"; exit 0 ;;
  part) part=${2:-} folder=${3:-} ;;
  build | whole) folder=${2:-} ;;
  *) stop 'order.sh build | part <name> | whole | parts, and a folder' ;;
esac
[ -n "$folder" ] || stop 'no folder was named'
mkdir -p "$folder"
folder=$(cd "$folder" && pwd)

if [ "$job" = build ]; then
  bash "$lib/suite.sh" chosen cluster-order | tee "$folder/chosen"
  grep -qx 'suite cluster-order: chosen' "$folder/chosen" || exit 0
  # suite.sh keeps these lists, and this program has nothing in them. A name that comes there has to be looked at here too.
  for file in left-out alone alone-root flushed as-root; do
    ! grep -q -- $'^'"$package"$'\t--example order\t' "$lib/$file.txt" || stop "$file.txt has a test of this program, and order.sh does not go by it"
  done
  if [ "${AYW_PREPARE:-}" = 1 ]; then
    bash "$lib/tools.sh" zig bpf-linker
    (cd virtax && rustup toolchain install && cargo fetch --locked)
  fi
  # The tree gets its file back, also when something fails here.
  cp "$source" "$folder/order.rs"
  trap 'cp "$folder/order.rs" "$source"' EXIT
  "$python" "$lib/order_parts.py" "$source" > "$folder/shared" || stop "$(cat "$folder/shared")"
  export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=${CARGO_PROFILE_DEV_DEBUG:-0}
  said=$(cd virtax && cargo test --locked --package "$package" --example order --no-run --message-format=json) || stop 'the program does not build'
  program=$("$python" -c 'import json, sys
for line in sys.stdin:
    m = json.loads(line) if line.startswith("{") else {}
    if m.get("reason") == "compiler-artifact" and m["target"]["name"] == "order" and m["profile"]["test"] and m.get("executable"):
        print(m["executable"])' <<< "$said" | tr -d '\r')
  [ -f "$program" ] || stop 'the build made no test program'
  cp "$program" "$folder/program"
  (cd virtax/cluster && "$folder/program" --list) | sed -n 's/: test$//p' | LC_ALL=C sort > "$folder/every"
  # As many as virtax's file has, and ours beside them.
  has=$(grep -cE '^\s*#\[(tokio::)?test' "$folder/order.rs" || true)
  [ "$(grep -vc '^shares::' "$folder/every")" = "$has" ] || stop "the program has other tests than the $has of $source"
  ! grep -qE '^\s*#\[ignore' "$folder/order.rs" || stop "$source has a test that is ignored, and order.sh does not go by it"
  echo "suite cluster-order: $has tests, and the seeds of one of them in $seeds_in parts: $(cat "$folder/shared")"
  echo 'run=1' >> "${GITHUB_OUTPUT:-/dev/null}"
  exit 0
fi

run() { # run <test>...: they pass, all of them, and none says that it skipped itself. What ran is added to $work/ran, as which.py reads it
  local rc=0
  # In the words of suite.sh, by which ran.py knows whose tests these are.
  echo "suite cluster-order: $package order"
  : > "$work/skipped"
  chmod +x "$folder/program"
  (cd virtax/cluster && env "CARGO_MANIFEST_DIR=$PWD" "VIRTAX_CHECK_SKIPPED=$work/skipped" "AYW_TALLY=$work/tally" "AYW_ORDER_DIR=$folder/found" \
    bash "$lib/run-one.sh" "$folder/program" --exact "$@") 2>&1 | tee "$work/log" || rc=1
  [ "$rc" = 0 ] || stop 'a test FAILED, see above'
  [ ! -s "$work/skipped" ] || { cat "$work/skipped"; stop 'a test skipped itself'; }
  sed -nE 's/^test (\S+)( - should panic)? \.\.\. ok$/passed\t\1/p' "$work/log" >> "$work/ran"
}
told() { # told <name>...: these ran here and passed. Prints that for the last job
  printf 'listed\t%s\n' "${mine[@]}" > "$work/every"
  printf 'listed\t%s\n' "$@" > "$work/own"
  grep -v $'^passed\tshares::' "$work/ran" > "$work/passed" || true # ignored: with none of virtax's the comparison is red
  "$python" "$lib/which.py" share "$work/every" "$work/own" "$work/passed" 2>&1
}
work=$(mktemp -d)
trap 'rm -r "$work"' EXIT
: > "$work/ran"

if [ "$job" = whole ]; then
  [ "${BUILT:-}" = success ] || stop "the build ended with '${BUILT:-nothing}'"
  [ "${RESULT:-}" = success ] || stop "the parts together ended with '${RESULT:-nothing}'"
  if [ "${RUN:-}" != 1 ]; then
    echo 'suite cluster-order: this commit needs no test of it, the job that builds says why'
    exit 0
  fi
fi
read -r -a seeds < "$folder/shared" || stop 'nothing says which test is shared out'
shared=${seeds[0]} seeds=("${seeds[@]:1}")
mapfile -t mine < <(grep -v '^shares::' "$folder/every")
[[ " ${mine[*]} " == *" $shared "* ]] || stop "$shared is no test of the program"
mkdir -p "$folder/found"

if [ "$job" = part ]; then
  case $part in
    short)
      mapfile -t names < <(printf '%s\n' "${mine[@]}" | grep -vxF -- "$shared")
      [ "${#names[@]}" -gt 0 ] || stop 'the program has no other test, so this part can go'
      run "${names[@]}"
      said=$(told "${names[@]}") || stop "$said"
      echo "short=$said" >> "${GITHUB_OUTPUT:-/dev/null}"
      echo "suite cluster-order: ${#names[@]} of ${#mine[@]} tests passed here"
      ;;
    seeds-[1-9])
      [[ " ${parts[*]} " == *" $part "* ]] || stop "no part called $part"
      export AYW_ORDER_SHARE="${part#seeds-} of $seeds_in"
      run shares::a_share_of_the_seeds
      echo "suite cluster-order: $(find "$folder/found" -maxdepth 1 -name 'seed-*.txt' | wc -l) of ${#seeds[@]} seeds are written down here"
      ;;
    *) stop "no part called $part" ;;
  esac
  exit 0
fi

# Each seed once, and no other.
[ "$(cd "$folder/found" && printf '%s\n' seed-*.txt | LC_ALL=C sort)" = "$(printf 'seed-%s.txt\n' "${seeds[@]}" | LC_ALL=C sort)" ] ||
  stop "the parts did not run these seeds, each once: ${seeds[*]}"
run shares::what_is_put_together_is_what_one_run_finds "$shared"
grep -qx $'passed\tshares::what_is_put_together_is_what_one_run_finds' "$work/ran" || stop 'our own test did not run'
said=$(told "$shared") || stop "$said"
all=$("$python" "$lib/which.py" whole "$(jq --arg here "$said" '. + {here: $here}' <<< "${SAID:-null}")" short here 2>&1) || stop "$all"
echo "suite cluster-order: $all of $package's program order, each in one place"
