#!/usr/bin/env bash
# The tests of every crate of virtax that we changed (changed.py), in parts that run side by side.
# suite.sh part <name> [root of the repository]; suite.sh parts names the parts.
# The tests that virtax marks as ignored, and where they run, are in virtax-ignored.txt.
#   AYW_SUITE_ALL=1     every crate of virtax counts as changed
#   AYW_PREPARE=1       installs what the build needs first (a throwaway machine: it uses sudo)
#   AYW_ROOT_TESTS=1    runs the tests that need root or /dev/kvm too (a throwaway machine only:
#                       they make network devices, rules and BPF programs)
set -euo pipefail
lib=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
stop() { echo "$1"; exit 1; }
parts=(cluster-lib cluster-rest storage-1 storage-2 storage-rest vm net rest)

case ${1:-} in
  parts)
    printf '%s\n' "${parts[@]}"
    exit 0
    ;;
  part) part=${2:-} ;;
  *) stop 'suite.sh part <name> | suite.sh parts' ;;
esac
[[ " ${parts[*]} " == *" $part "* ]] || stop "no part called $part"
cd "${3:-$lib/../..}"
python=$(command -v python3 || command -v python)
list=$PWD/tests/ci/virtax-ignored.txt

# Which part runs what of a changed crate: lines "<package> <what>", what being all, lib, not-lib or
# shard1/shard2 (half of the library's tests). The folder decides, so that a new crate is not lost.
takes() { # takes <package> <crate folder>
  local name=$1 folder=${2#virtax/} home
  case $folder in
    cluster | cluster/*) home=cluster ;;
    worker/storage | worker/storage/*) home=storage ;;
    worker/vmm | worker/vmm/* | worker/kernel | machine | guest/*) home=vm ;;
    worker/network | worker/network/* | fabric | fabric/* | installer | worker/bin | worker/images) home=net ;;
    *) home=rest ;;
  esac
  case $part in
    cluster-lib) if [ "$home" = cluster ] && [ "$name" = virtax-cluster ]; then echo "$name lib"; fi ;;
    cluster-rest)
      if [ "$home" = cluster ]; then
        if [ "$name" = virtax-cluster ]; then echo "$name not-lib"; else echo "$name all"; fi
      fi
      ;;
    storage-1 | storage-2) if [ "$name" = virtax-storage ]; then echo "$name shard${part#storage-}"; fi ;;
    storage-rest)
      if [ "$home" = storage ]; then
        if [ "$name" = virtax-storage ]; then echo "$name not-lib"; else echo "$name all"; fi
      fi
      ;;
    *) if [ "$home" = "$part" ]; then echo "$name all"; fi ;;
  esac
}

if [ "${AYW_SUITE_ALL:-}" = 1 ]; then
  crates=$(cd virtax && cargo metadata --no-deps --format-version 1 | "$python" -c '
import json, os, sys
data = json.load(sys.stdin)
for p in data["packages"]:
    folder = os.path.relpath(os.path.dirname(p["manifest_path"]), data["workspace_root"]).replace(os.sep, "/")
    print("virtax", "virtax", p["name"], 1, "virtax/" + folder, sep="\t")') || stop 'cargo cannot list virtax'
else
  crates=$("$python" "$lib/changed.py") || stop "$crates"
fi
selected=()
while IFS=$'\t' read -r kind where name _ folder; do
  # An eBPF program is a workspace of its own without tests; the rust job lints it.
  if [ "$kind" != virtax ] || [ "$where" != virtax ]; then continue; fi
  line=$(takes "$name" "$folder")
  if [ -n "$line" ]; then selected+=("$line"); fi
done <<< "$crates"
if [ ${#selected[@]} = 0 ]; then
  echo "suite $part: 0 changed crates of virtax in this part, so no test to run"
  exit 0
fi
printf 'suite %s: %s\n' "$part" "${selected[*]}"

if [ "${AYW_PREPARE:-}" = 1 ]; then
  bash "$lib/tools.sh" zig bpf-linker
  sudo apt-get update -qq
  sudo apt-get install -y -qq --no-install-recommends erofs-utils > /dev/null
  # virtax's own check needs this for its DNS test, and /dev/kvm for the tests that boot a machine.
  sudo sysctl -qw net.ipv4.ip_unprivileged_port_start=0
  if [ -e /dev/kvm ]; then sudo chmod a+rw /dev/kvm; fi
  (cd virtax && rustup toolchain install && cargo fetch --locked)
  (cd virtax/worker/ebpf && rustup toolchain install)
  (cd virtax/worker/images && GOTOOLCHAIN=local go mod download)
  VIRTAX_KERNEL_HEADERS=$(bash "$lib/headers.sh")
  export VIRTAX_KERNEL_HEADERS
fi
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=${CARGO_PROFILE_DEV_DEBUG:-line-tables-only}

cd virtax
log=$(mktemp)
ran() { # ran <command...>: runs it, keeps what it said
  "$@" 2>&1 | tee -a "$log" || stop "suite $part: tests failed"
}

flags_but_lib() { # flags_but_lib <package>: the cargo test words for all of its targets but the library
  cargo metadata --no-deps --format-version 1 | "$python" -c '
import json, sys
package = next(p for p in json.load(sys.stdin)["packages"] if p["name"] == sys.argv[1])
for t in package["targets"]:
    for kind in ("bin", "test", "example"):
        if t["test"] and kind in t["kind"]:
            print("--" + kind, t["name"])' "$1"
}

programs() { # programs <cargo test words...>: the test programs that these words build
  local built
  built=$(cargo test --locked "$@" --no-run --message-format=json) || stop "suite $part: does not build: $*"
  printf '%s\n' "$built" | grep '"profile":{[^}]*"test":true' | sed -n 's/.*"executable":"\([^"]*\)".*/\1/p'
}

# virtax's own check runs these with sudo, one row per place; the same rows here.
root_rows() { # root_rows <package>
  local package=$1 worker
  case $package in
    virtax-network) as_root "$(programs --package "$package")" ;;
    virtax-worker) as_root "$(programs --package "$package" --bin virtax-worker)" as_root ;;
    virtax-fabric) as_root "$(programs --package "$package" --lib)" as_root ;;
    virtax-init)
      as_root "$(programs --package "$package" --test tunnel)" as_root
      as_root "$(programs --package "$package" --lib)" as_root
      ;;
    virtax-install)
      worker=$(cargo build --locked --package virtax-worker --bin virtax-worker --message-format=json |
        sed -n 's/.*"executable":"\([^"]*\)".*/\1/p')
      [ -n "$worker" ] || stop "suite $part: no worker program was built"
      as_root "$(programs --package "$package" --bin virtax-install)" as_root \
        "VIRTAX_WORKER=$worker" "VIRTAX_CHECK_SKIPPED=$(mktemp)"
      ;;
    *) stop "suite $part: $package has tests for root and suite.sh has no row for it" ;;
  esac
}

as_root() { # as_root <programs, one a line> [filter] [NAME=value...]
  local found=$1 filter=${2:-} program
  shift
  if [ $# -gt 0 ]; then shift; fi
  [ -n "$found" ] || stop "suite $part: no test program for a root row"
  local sudo
  read -r -a sudo <<< "${AYW_SUDO:-sudo -n}"
  while read -r program; do
    ran "${sudo[@]}" env "$@" "$program" --ignored ${filter:+"$filter"}
  done <<< "$found"
}

kvm_rows() { # kvm_rows <package>
  local package=$1 wanted names
  [ -r /dev/kvm ] && [ -w /dev/kvm ] || stop "suite $part: /dev/kvm cannot be used here"
  wanted=$(awk -F '\t' -v p="$package" '$1 == p && $4 == "kvm" { print $3 }' "$list")
  names=$(cargo test --locked --package "$package" --lib -- --list --ignored 2> /dev/null |
    sed -n 's/: test$//p' | awk -v wanted="$wanted" 'BEGIN { split(wanted, w, "\n"); for (i in w) is[w[i]] = 1 }
      { n = split($0, parts, "::"); if (parts[n] in is) print }')
  [ -n "$names" ] || stop "suite $part: no test of $package for /dev/kvm was found"
  # shellcheck disable=SC2086 # one word a test
  ran cargo test --locked --package "$package" --lib -- --ignored --exact $names
}

# Each listed test that this run was to run with root or /dev/kvm says ok.
seen_ok() { # seen_ok <package> <root|kvm>
  local name missing=0
  while read -r name; do
    grep -qE "^test (.*::)?$name( - should panic)? \.\.\. ok$" "$log" || { echo "did not run: $name"; missing=1; }
  done < <(awk -F '\t' -v p="$1" -v w="$2" '$1 == p && $4 == w { print $3 }' "$list")
  [ "$missing" = 0 ] || stop "suite $part: listed tests of $1 did not run"
}

listed() { # listed <package> <where>: how many ignored tests of it the list puts there
  awk -F '\t' -v p="$1" -v w="$2" '$1 == p && $4 == w' "$list" | wc -l
}

not_run=0
for line in "${selected[@]}"; do
  read -r name what <<< "$line"
  case $what in
    all) ran cargo test --locked --package "$name" ;;
    lib)
      ran cargo test --locked --package "$name" --lib
      ran cargo test --locked --package "$name" --doc
      ;;
    not-lib)
      mapfile -t flags < <(flags_but_lib "$name" | tr ' ' '\n')
      if [ ${#flags[@]} -gt 0 ]; then ran cargo test --locked --package "$name" "${flags[@]}"; fi
      ;;
    shard*)
      all=$(cargo test --locked --package "$name" --lib -- --list | sed -n 's/: test$//p' | LC_ALL=C sort)
      [ -n "$all" ] || stop "suite $part: the library of $name lists no test"
      names=$(awk -v n="${what#shard}" 'NR % 2 == n % 2' <<< "$all")
      echo "suite $part: $(wc -l <<< "$names") of $(wc -l <<< "$all") tests of the library of $name"
      # shellcheck disable=SC2086 # one word a test
      if [ -n "$names" ]; then ran cargo test --locked --package "$name" --lib -- --exact $names; fi
      ;;
  esac
  root=$(listed "$name" root)
  kvm=$(listed "$name" kvm)
  # A crate that runs in halves has no place for rows with root or /dev/kvm: say so, do not drop them.
  if [ "$what" != all ]; then
    [ "$root$kvm" = 00 ] || stop "suite $part: $name has tests for root or /dev/kvm and runs in parts"
    case $what in lib | shard1) not_run=$((not_run + $(listed "$name" 'not run'))) ;; esac
    continue
  fi
  not_run=$((not_run + $(listed "$name" 'not run')))
  if [ "${AYW_ROOT_TESTS:-}" != 1 ]; then
    not_run=$((not_run + root + kvm))
    continue
  fi
  if [ "$root" -gt 0 ]; then
    root_rows "$name"
    seen_ok "$name" root
  fi
  if [ "$kvm" -gt 0 ]; then
    kvm_rows "$name"
    seen_ok "$name" kvm
  fi
done

passed=$(sed -n 's/^test result: ok\. \([0-9]*\) passed.*/\1/p' "$log" | awk '{ n += $1 } END { print n + 0 }')
[ "$passed" -gt 0 ] || [[ $part == cluster-rest || $part == storage-rest ]] ||
  stop "suite $part: no test passed in what was selected"
echo "suite $part: ${#selected[@]} changed crates of virtax, $passed tests passed, $not_run listed ignored tests not run here"
