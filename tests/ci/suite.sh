#!/usr/bin/env bash
# The tests of every crate of virtax that we changed (changed.py), in parts that run side by side.
# suite.sh part <name> [root of the repository]; suite.sh parts names the parts.
# suite.sh chosen <name> says only whether the part has to run for this commit. order.sh asks that for cluster-order, whose tests GitHub shares
# out between jobs of their own. By hand it is a part like the others.
# The tests that virtax marks as ignored, and where they run, are in virtax-ignored.txt.
# The tests that a runner does not run are in left-out.txt; suite.sh left-out [package] runs them.
# The tests that run one at a time, after the others of their crate, are in alone.txt.
# The tests that run once more, to see that what they write is on the drive, are in flushed.txt.
#   AYW_SUITE_ALL=1     every crate of virtax counts as changed
#   AYW_BASE=<commit>   a branch's run: a part whose crates the branch cannot have changed (touched.py)
#                       is not run again when GitHub says that the same part is green on that commit of
#                       main. "HEAD^1" is that commit where a pull request's merge is checked out. It asks
#                       with "gh", about GITHUB_REPOSITORY.
#   AYW_PREPARE=1       installs what the build needs first (a throwaway machine: it uses sudo)
#   AYW_ROOT_TESTS=1    runs the tests that need root or /dev/kvm too (a throwaway machine only:
#                       they make network devices, rules and BPF programs)
set -euo pipefail
lib=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=/dev/null
. "$lib/fetch.sh"
stop() { echo "$1"; exit 1; }
# Before all that can take long, so that the log of a job that stood still ends with the name of what it stood in.
now() { echo "suite $part: after $SECONDS s: $1"; }
parts=(cluster-lib-1 cluster-lib-2 cluster-rest-1 cluster-rest-2 cluster-rest-3 cluster-rest-4
  storage-1 storage-2 storage-engine-1 storage-engine-2 storage-rest vm net node
  worker-1 worker-2 worker-3 worker-4 worker-alone-1 worker-alone-2 worker-root rest-1 rest-2 rest-3)

case ${1:-} in
  parts)
    printf '%s\n' "${parts[@]}"
    exit 0
    ;;
  part | chosen) part=${2:-} ;;
  left-out) part='left-out' ;;
  *) stop 'suite.sh part <name> | suite.sh parts | suite.sh left-out [package]' ;;
esac
[[ $part == left-out || $part == cluster-order || " ${parts[*]} " == *" $part "* ]] || stop "no part called $part"
cd "${3:-$lib/../..}"
python=$(command -v python3 || command -v python)
list=$PWD/tests/ci/virtax-ignored.txt
no_tests=$PWD/tests/ci/virtax-no-tests.txt
skips=$PWD/tests/ci/virtax-skips.txt
left=$PWD/tests/ci/left-out.txt
[ -f "$no_tests" ] && [ -f "$skips" ] && [ -f "$left" ] || stop 'a list beside virtax-ignored.txt is missing'
alone=$PWD/tests/ci/alone.txt
[ -f "$alone" ] || stop 'a list beside virtax-ignored.txt is missing'
# Tests for root that do not run beside the others of their program either: the same three columns.
alone_root=$PWD/tests/ci/alone-root.txt
[ -f "$alone_root" ] || stop 'a list beside virtax-ignored.txt is missing'
flushed=$PWD/tests/ci/flushed.txt
[ -f "$flushed" ] || stop 'a list beside virtax-ignored.txt is missing'
flushed_rows() { grep -v -e '^#' -e '^$' "$flushed" || true; }
alone_root_rows() { grep -v -e '^#' -e '^$' "$alone_root" || true; }
left_rows() { grep -v -e '^#' -e '^$' "$left" || true; }
# The number of tests left out stands in a file of its own, so that the list cannot grow or shrink unseen.
allowed=$(cat "$PWD/tests/ci/left-out-count.txt") || stop 'tests/ci/left-out-count.txt is missing'
named=$(left_rows | wc -l)
[ "$((named))" = "$allowed" ] || stop "$((named)) tests are left out, and left-out-count.txt says $allowed"
as_root_file=$PWD/tests/ci/as-root.txt
[ -f "$as_root_file" ] || stop 'a list beside virtax-ignored.txt is missing'
rooted_rows() { grep -v -e '^#' -e '^$' "$as_root_file" || true; }
alone_rows() { grep -v -e '^#' -e '^$' "$alone" || true; }
# Neither of the two lists' tests runs beside the others of its crate. A name counts only for its own
# crate and test program: another test program's test of the same name still runs.
apart() { # apart <package> <cargo test words>
  { left_rows; alone_rows; } | awk -F '\t' -v p="$1" -v w="$2" '$1 == p && $2 == w { print $3 }'
}

# Each name in left-out.txt, alone.txt and flushed.txt is still one test of its crate, and begins no other: --skip
# would drop both.
if [ -n "$(left_rows; alone_rows; alone_root_rows; flushed_rows)" ]; then
  folders=$(cd virtax && cargo metadata --no-deps --format-version 1 | "$python" -c '
import json, os, sys
for p in json.load(sys.stdin)["packages"]:
    print(p["name"], os.path.dirname(p["manifest_path"]), sep="\t")' | tr -d '\r') || stop 'cargo cannot list virtax'
  while IFS=$'\t' read -r package _ test _; do
    folder=$(awk -F '\t' -v p="$package" '$1 == p { print $2 }' <<< "$folders")
    [ -n "$folder" ] || stop "left-out.txt, alone.txt or flushed.txt: no crate of virtax is called $package"
    found=$({ grep -rhE "fn ${test##*::}[A-Za-z0-9_]*[(<]" --include='*.rs' "$folder" || true; } | wc -l)
    [ "$found" = 1 ] || stop "left-out.txt, alone.txt or flushed.txt: $test of $package is not the name of one test ($found functions)"
  done <<< "$(left_rows; alone_rows; alone_root_rows; flushed_rows)"
fi

if [ "$part" = left-out ]; then
  [ "${2:-all}" != all ] && wanted=$2 || wanted=''
  cd virtax
  # The worker's build takes Go modules, which its build script may not fetch itself.
  if [ -d worker/images ]; then (cd worker/images && GOTOOLCHAIN=local go mod download) || stop 'go cannot fetch the modules of virtax'; fi
  ran=0 passed=0 incomplete=0 out=$(mktemp)
  while IFS=$'\t' read -r package words test _; do
    if [ -z "$package" ] || { [ -n "$wanted" ] && [ "$package" != "$wanted" ]; }; then continue; fi
    ran=$((ran + 1))
    # shellcheck disable=SC2086 # two words name a program
    if cargo test --locked --package "$package" $words -- --exact "$test" > "$out" 2>&1 &&
      grep -q '^test result: ok\. 1 passed' "$out"; then
      passed=$((passed + 1))
      echo "left out, run here: $package $test: passed"
    elif grep -q '^INCOMPLETE, neither passed nor failed: ' "$out"; then
      grep '^INCOMPLETE, neither passed nor failed: ' "$out"
      incomplete=$((incomplete + 1))
      echo "left out, run here: $package $test: INCOMPLETE"
    else
      tail -n 30 "$out"
      echo "left out, run here: $package $test: FAILED"
    fi
  done <<< "$(left_rows)"
  [ "$ran" -gt 0 ] || stop "no test of $wanted is left out, so nothing ran"
  [ "$incomplete" = 0 ] || echo "left-out: $incomplete incomplete, to be run again on a quiet computer"
  echo "left-out: $passed of $ran passed, of $(git rev-parse --short=9 HEAD)"
  [ "$passed" = "$ran" ]
  exit
fi

# Which part runs what of a changed crate: lines "<package> <what>". The folder decides, so that a new
# crate is not lost. A crate too slow for one job is cut: lib1/lib2 are halves of the library's tests,
# engine1/engine2 halves of the tests of storage's largest test program, quarter1 to quarter4 every
# fourth one of the cluster's programs, bins1 to bins4 quarters of the worker's tests, root its tests for
# root alone, others is storage's programs without the largest.
large=engine
# One program of the cluster takes six to nine minutes on a runner by itself, so it has the part cluster-order, and order.sh.
long=order
takes() { # takes <package> <crate folder>
  local name=$1 folder=${2#virtax/} home
  case $folder in
    cluster | cluster/*) home=cluster ;;
    worker/storage | worker/storage/*) home=storage ;;
    worker/vmm | worker/vmm/* | worker/kernel | machine | guest/*) home=vm ;;
    worker/network | worker/network/* | fabric | fabric/*) home=net ;;
    installer | worker/images) home=node ;;
    worker/bin) home=worker ;;
    *)
      case $name in
        virtax | virtax-cli | virtax-client) home=rest-1 ;;
        virtax-control | virtax-control-api) home=rest-2 ;;
        *) home=rest-3 ;;
      esac
      ;;
  esac
  case $part in
    cluster-lib-[12]) if [ "$name" = virtax-cluster ]; then echo "$name lib${part##*-}"; fi ;;
    cluster-order) if [ "$name" = virtax-cluster ]; then echo "$name order"; fi ;;
    cluster-rest-[1234])
      if [ "$name" = virtax-cluster ]; then
        echo "$name quarter${part##*-}"
      elif [ "$home" = cluster ] && [ "$part" = cluster-rest-1 ]; then
        echo "$name all"
      fi
      ;;
    storage-[12]) if [ "$name" = virtax-storage ]; then echo "$name lib${part##*-}"; fi ;;
    storage-engine-[12]) if [ "$name" = virtax-storage ]; then echo "$name engine${part##*-}"; fi ;;
    storage-rest)
      if [ "$home" = storage ]; then
        if [ "$name" = virtax-storage ]; then echo "$name others"; else echo "$name all"; fi
      fi
      ;;
    worker-[1234])
      if [ "$home" = worker ]; then echo "$name bins${part##*-}"; fi
      ;;
    worker-alone-[12]) if [ "$home" = worker ]; then echo "$name alone${part##*-}"; fi ;;
    worker-root) if [ "$home" = worker ]; then echo "$name root"; fi ;;
    *) if [ "$home" = "$part" ]; then echo "$name all"; fi ;;
  esac
}

found=''
if [ "${AYW_SUITE_ALL:-}" != 1 ]; then
  found=$("$python" "$lib/changed.py") || stop "$found"
  unowned=$(awk -F '\t' '$1 == "every" { print $3 }' <<< "$found")
  [ -z "$unowned" ] || echo "suite $part: $unowned belongs to no crate, so every crate is tested"
fi
if [ "${AYW_SUITE_ALL:-}" = 1 ] || [ -n "${unowned:-}" ]; then
  crates=$(cd virtax && cargo metadata --no-deps --format-version 1 | "$python" -c '
import json, os, sys
data = json.load(sys.stdin)
for p in data["packages"]:
    folder = os.path.relpath(os.path.dirname(p["manifest_path"]), data["workspace_root"]).replace(os.sep, "/")
    print("virtax", "virtax", p["name"], 1, "virtax/" + folder, sep="\t")') || stop 'cargo cannot list virtax'
else
  crates=$found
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

if [ -n "${AYW_BASE:-}" ] && [ "${AYW_SUITE_ALL:-}" != 1 ]; then
  # On anything but a merge, HEAD^1 would be the branch's own commit before the last.
  [ "$AYW_BASE" != 'HEAD^1' ] || git rev-parse -q --verify 'HEAD^2^{commit}' > /dev/null ||
    stop "suite $part: AYW_BASE is HEAD^1, and HEAD is no merge"
  base=$(git rev-parse -q --verify "$AYW_BASE^{commit}") || stop "suite $part: there is no commit $AYW_BASE"
  touched=$("$python" "$lib/touched.py" "$base" | tr -d '\r') || stop "suite $part: touched.py failed: $touched"
  why=''
  if grep -q '^every' <<< "$touched"; then
    why="$(cut -f2 <<< "$touched")"
  else
    for line in "${selected[@]}"; do
      if grep -qxF -- "${line%% *}" <<< "$touched"; then why="${line%% *} is touched"; fi
    done
  fi
  if [ -z "$why" ]; then
    said=$(gh api -X GET "repos/${GITHUB_REPOSITORY:?}/commits/$base/check-runs" -f check_name="suite ($part)" \
      -f per_page=100 --jq '.check_runs[] | select(.app.slug == "github-actions") | .status + " " + (.conclusion // "none")') ||
      said='GitHub did not answer'
    said=$(tr -d '\r' <<< "$said")
    if [ -n "$said" ] && ! grep -qvxF 'completed success' <<< "$said"; then
      echo "suite $part: not touched, green on main ${base:0:9}"
      exit 0
    fi
    why="not touched, but not green on main ${base:0:9}: ${said:-no run of it there}"
  fi
  echo "suite $part: runs, because: $why"
fi
if [ "$1" = chosen ]; then
  echo "suite $part: chosen"
  exit 0
fi
unset GH_TOKEN

if [ "${AYW_PREPARE:-}" = 1 ]; then
  now 'loads zig, bpf-linker and pebble'
  bash "$lib/tools.sh" zig bpf-linker pebble
  now "installs Ubuntu's packages"
  # The monitor's tests of an end at any moment read with bpftrace what KVM holds of a processor.
  # flushed.sh reads with strace how a test writes.
  packages erofs-utils bpftrace strace
  if [[ " ${selected[*]} " == *" virtax-guest-module "* ]]; then
    now 'installs LLVM'
    bash "$lib/tools.sh" llvm
  fi
  # virtax's own check needs this for its DNS test, and /dev/kvm for the tests that boot a machine.
  sudo sysctl -qw net.ipv4.ip_unprivileged_port_start=0
  # The installer's tests compare a network before and after. A new address is "tentative" for a second,
  # which fails the comparison by chance, so new namespaces here make no such check of an address.
  sudo sysctl -qw net.core.devconf_inherit_init_net=1 net.ipv6.conf.default.accept_dad=0
  # Its machine's tests make namespaces as a plain user, which Ubuntu 24.04 refuses as it comes.
  if [ -e /proc/sys/kernel/apparmor_restrict_unprivileged_userns ]; then
    sudo sysctl -qw kernel.apparmor_restrict_unprivileged_userns=0
  fi
  if [ -e /dev/kvm ]; then sudo chmod a+rw /dev/kvm; fi
  now 'loads the crates that virtax needs'
  (cd virtax && rustup toolchain install && cargo fetch --locked)
  (cd virtax/worker/ebpf && rustup toolchain install)
  now 'loads the Go modules that virtax needs'
  (cd virtax/worker/images && GOTOOLCHAIN=local go mod download)
  now 'loads the headers of the kernel'
  VIRTAX_KERNEL_HEADERS=$(bash "$lib/headers.sh")
  export VIRTAX_KERNEL_HEADERS
fi
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=${CARGO_PROFILE_DEV_DEBUG:-0}

cd virtax
log=$(mktemp)
trap '[ -z "$memory_tmp" ] || rm -rf -- "$memory_tmp"' EXIT
# A test of virtax that cannot run on a machine writes a line "SKIPPED <test>: why" here and says ok.
skipped=$(mktemp)
export VIRTAX_CHECK_SKIPPED=$skipped
# Every test program runs through run-one.sh, which counts it from its own summary.
export AYW_TALLY
# A folder of its own: the tests for root write here too, and Linux refuses root a file of another in /tmp.
AYW_TALLY=$(mktemp -d)/tally
: > "$AYW_TALLY"
host=$(rustc -vV | sed -n 's/^host: //p' | tr 'a-z-' 'A-Z_')
[ -n "$host" ] || stop "suite $part: rustc does not say what it builds for"
export "CARGO_TARGET_${host}_RUNNER=bash $lib/run-one.sh"
# A failure does not end the part at once: the crates after it are tested too, so one run shows all.
broke=0 failed=() memory_tmp='' first_tmp=${TMPDIR:-/tmp}
ran() { # ran <command...>: runs it, keeps what it said
  "$@" 2>&1 | tee -a "$log" || broke=1
}

programs_of() { # programs_of <package>: "--bin|--test|--example name" for each of its test programs
  cargo metadata --no-deps --format-version 1 | "$python" -c '
import json, sys
package = next(p for p in json.load(sys.stdin)["packages"] if p["name"] == sys.argv[1])
found = []
for t in package["targets"]:
    for kind in ("bin", "test", "example"):
        if t["test"] and kind in t["kind"]:
            found.append("--%s %s" % (kind, t["name"]))
print("\n".join(sorted(found)))' "$1" | tr -d '\r'
}

loaded_by_tests() { # loaded_by_tests <package>: it makes a shared library
  local kinds
  kinds=$(cargo metadata --no-deps --format-version 1 | "$python" -c '
import json, sys
package = next(p for p in json.load(sys.stdin)["packages"] if p["name"] == sys.argv[1])
print(" ".join(k for t in package["targets"] for k in t["crate_types"]))' "$1" | tr -d '\r')
  [[ " $kinds " == *" cdylib "* ]]
}

has_library() { # has_library <package>
  cargo metadata --no-deps --format-version 1 | "$python" -c '
import json, sys
package = next(p for p in json.load(sys.stdin)["packages"] if p["name"] == sys.argv[1])
sys.exit(not any("lib" in t["kind"] or "rlib" in t["kind"] for t in package["targets"]))' "$1"
}

every() { # every <n> <of how many> <lines>: the n-th of each so many lines
  awk -v n="$1" -v k="$2" 'NR % k == n % k' <<< "$3"
}

# A further "cargo test" builds the worker again, which takes minutes. So where a part starts its programs
# one after another, every test program of the package is built by one call of cargo and started here.
made_dir=$(mktemp -d)
built=''
made() { # made <package>: a line "kind name folder program" for each test program of it, in $made_dir/<package>
  local file="$made_dir/$1" said
  [ ! -s "$file" ] || return 0
  echo "suite $part: builds every test program of $1 in one call" >&2
  said=$(cargo test --locked --package "$1" --no-run --message-format=json) || stop "suite $part: does not build: $1"
  printf '%s\n' "$said" | "$python" -c '
import json, os, sys
for line in sys.stdin:
    m = json.loads(line)
    if m.get("reason") == "compiler-artifact" and m["profile"]["test"] and m.get("executable"):
        kind = next((k for k in m["target"]["kind"] if k in ("bin", "test", "example")), "lib")
        print(kind, m["target"]["name"], os.path.dirname(m["manifest_path"]), m["executable"], sep="\t")' |
    tr -d '\r' > "$file"
  [ -s "$file" ] || stop "suite $part: $1 builds no test program"
  echo "suite $part: built after $SECONDS s of this part" >&2
}

row_of() { # row_of <package> [cargo words for one program]: its lines of made
  local kind='' name=''
  read -r kind name <<< "${2:-}"
  awk -F '\t' -v k="${kind#--}" -v n="$name" '(k == "" || $1 == k) && (n == "" || $2 == n)' "$made_dir/$1"
}

direct() { # direct <package> <cargo words for one program> <arguments of it...>: as "cargo test" starts it
  local package=$1 words=$2 row folder program over
  shift 2
  row=$(row_of "$package" "$words")
  [ "$(grep -c . <<< "$row")" = 1 ] || { echo "suite $part: not one test program for $package $words"; return 1; }
  IFS=$'\t' read -r _ _ folder program <<< "$row"
  over=${program%/*}
  over=${over%/deps}
  over=${over%/examples}
  (cd "$folder" && CARGO_MANIFEST_DIR=$folder LD_LIBRARY_PATH="$over/deps:$over:$(rustc --print sysroot)/lib" \
    bash "$lib/run-one.sh" "$program" "$@")
}

tests_of() { # tests_of <package> <cargo words for one program> <arguments of it...>
  local package=$1 words=$2
  shift 2
  if [ -n "$built" ]; then
    direct "$package" "$words" "$@"
  else
    # shellcheck disable=SC2086 # two words name a program
    cargo test --locked --no-fail-fast --package "$package" $words -- "$@"
  fi
}

run_half() { # run_half <package> <1|2> <cargo test words for one target>: half of its tests, by name
  # With MAY_BE_EMPTY=1 a program without tests is passed over: the crate is judged as a whole.
  local name=$1 n=$2 all names
  shift 2
  [ -z "$built" ] || made "$name"
  all=$(tests_of "$name" "$*" --list | sed -n 's/: test$//p' | LC_ALL=C sort |
    { grep -vxF -f <(apart "$name" "$*") || true; })
  if [ -z "$all" ]; then
    [ "${MAY_BE_EMPTY:-}" = 1 ] && return 0
    stop "suite $part: $name $* lists no test"
  fi
  names=$(every "$n" "${CUT:-2}" "$all")
  echo "suite $part: $(grep -c . <<< "$names") of $(wc -l <<< "$all") tests of $name $*"
  # shellcheck disable=SC2086 # one word a test
  if [ -n "$names" ]; then ran tests_of "$name" "$*" --exact $names; fi
}

run_programs() { # run_programs <package> <lines of programs_of>
  local words=()
  [ -n "$2" ] || return 0
  # shellcheck disable=SC2086 # two words a program
  read -r -d '' -a words <<< "$2" || true
  ran cargo test --locked --no-fail-fast --package "$1" "${words[@]}" -- "${skip[@]}"
}

run_alone() { # run_alone <package> [1|2]: its tests of alone.txt, one at a time, all of them or every second
  local package words test out rows
  out=$(mktemp)
  rows=$(alone_rows | awk -F '\t' -v p="$1" '$1 == p')
  if [ -n "${2:-}" ]; then rows=$(every "$2" 2 "$rows"); fi
  if [ -n "$built" ] && [ -n "$rows" ]; then made "$1"; fi
  while IFS=$'\t' read -r package words test; do
    [ -n "$package" ] || continue
    now "runs alone: $package $test"
    if tests_of "$package" "$words" --exact "$test" > "$out" 2>&1 &&
      grep -q '^test result: ok\. 1 passed' "$out"; then
      echo "suite $part: run alone: $package $test: ok"
    else
      echo "suite $part: run alone: $package $test: FAILED"
      broke=1
    fi
    tee -a "$log" < "$out"
  done <<< "$rows"
}

run_flushed() { # run_flushed <package>: its tests of flushed.txt once more, through flushed.sh, which counts no test
  local package words test out
  out=$(mktemp)
  while IFS=$'\t' read -r package words test; do
    [ "$package" = "$1" ] || continue
    now "watches the writes of: $package $test"
    # shellcheck disable=SC2086 # two words name a program
    if env "CARGO_TARGET_${host}_RUNNER=bash $lib/flushed.sh" cargo test --locked --package "$package" $words -- --exact "$test" \
      > "$out" 2>&1 && grep -q '^test result: ok\. 1 passed' "$out" && grep -q '^flushed: [1-9]' "$out"; then
      echo "suite $part: on the drive before its answer: $package $test: ok"
    else
      echo "suite $part: on the drive before its answer: $package $test: FAILED"
      broke=1
    fi
    tee -a "$log" < "$out"
  done <<< "$(flushed_rows)"
}

run_rooted() { # run_rooted <package>: its tests of as-root.txt, each as root by its name
  local package words test program out sudo
  out=$(mktemp)
  read -r -a sudo <<< "${AYW_SUDO:-sudo -n}"
  while IFS=$'\t' read -r package words test; do
    [ "$package" = "$1" ] || continue
    # shellcheck disable=SC2086 # two words name a program
    program=$(programs --package "$package" $words)
    [ "$(grep -c . <<< "$program")" = 1 ] || stop "suite $part: not one test program for $package $words"
    now "runs as root: $package $test"
    if "${sudo[@]}" "$program" --exact "$test" > "$out" 2>&1 && grep -q '^test result: ok\. 1 passed' "$out"; then
      echo "suite $part: run as root: $package $test: ok"
    else
      cat "$out"
      echo "suite $part: run as root: $package $test: FAILED"
      broke=1
    fi
  done <<< "$(rooted_rows)"
}

programs() { # programs --package <package> [cargo words for one program]: its test programs
  made "$2"
  row_of "$2" "${*:3}" | cut -f4
}

# virtax's own check runs these with sudo, one row per place; the same rows here.
root_rows() { # root_rows <package>
  local package=$1 worker
  rooted_package=$package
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
      as_root "$(programs --package "$package" --bin virtax-install)" as_root "VIRTAX_WORKER=$worker"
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
  local alone test out skip=() programs=()
  alone=$(alone_root_rows | awk -F '\t' -v p="$rooted_package" '$1 == p { print $3 }')
  for test in $alone; do skip+=(--skip "$test"); done
  while read -r program; do
    programs+=("$program")
    # sudo drops the variables of this run, so the file of skipped tests is named again.
    ran "${sudo[@]}" env "VIRTAX_CHECK_SKIPPED=$skipped" "AYW_TALLY=$AYW_TALLY" "$@" bash "$lib/run-one.sh" "$program" --ignored ${filter:+"$filter"} "${skip[@]}"
  done <<< "$found"
  out=$(mktemp)
  for test in $alone; do
    local passed=0
    now "runs alone as root: $rooted_package $test"
    for program in "${programs[@]}"; do
      # A program without this test runs none and says so: the test has to pass in one of them.
      ran "${sudo[@]}" env "VIRTAX_CHECK_SKIPPED=$skipped" "AYW_TALLY=$AYW_TALLY" "$@" bash "$lib/run-one.sh" "$program" --ignored --exact "$test" > "$out"
      cat "$out"
      if grep -q '^test result: ok\. 1 passed' "$out"; then passed=1; fi
    done
    if [ "$passed" = 1 ]; then
      echo "suite $part: run alone as root: $rooted_package $test: ok"
    else
      echo "suite $part: run alone as root: $rooted_package $test: FAILED"
      broke=1
    fi
  done
}

kvm_rows() { # kvm_rows <package>
  local package=$1 wanted names targets target found=0
  [ -r /dev/kvm ] && [ -w /dev/kvm ] || stop "suite $part: /dev/kvm cannot be used here"
  wanted=$(awk -F '\t' -v p="$package" '$1 == p && $4 == "kvm" { print $3 }' "$list")
  # A test in the crate's folder tests is in a program of that file's name, any other in the library.
  targets=$(awk -F '\t' -v p="$package" '$1 == p && $4 == "kvm" { print $2 }' "$list" |
    sed -E -e '/\/src\//s/.*/--lib/' -e 's|.*/tests/([^/]+)\.rs$|--test \1|' | LC_ALL=C sort -u)
  while IFS= read -r target; do
    # shellcheck disable=SC2086 # two words name a program
    names=$(cargo test --locked --package "$package" $target -- --list --ignored 2> /dev/null |
      sed -n 's/: test$//p' | awk -v wanted="$wanted" 'BEGIN { split(wanted, w, "\n"); for (i in w) is[w[i]] = 1 }
        { n = split($0, parts, "::"); if (parts[n] in is) print }')
    [ -n "$names" ] || continue
    found=1
    # shellcheck disable=SC2086 # two words name a program, and one word a test
    ran cargo test --locked --no-fail-fast --package "$package" $target -- --ignored --exact $names
  done <<< "$targets"
  [ "$found" = 1 ] || stop "suite $part: no test of $package for /dev/kvm was found"
}

# Each listed test that this run was to run with root or /dev/kvm says ok. Another program
# can write into the same line right behind "ok" (tests/ci/test_seen_ok.py), so the line
# may go on after it, but not with a letter, a digit or "_".
seen_ok() { # seen_ok <package> <root|kvm>
  local name missing=0
  while read -r name; do
    grep -qE "^test (.*::)?$name( - should panic)? \.\.\. ok([^[:alnum:]_]|$)" "$log" || { echo "did not run: $name"; missing=1; }
  done < <(awk -F '\t' -v p="$1" -v w="$2" '$1 == p && $4 == w { print $3 }' "$list")
  [ "$missing" = 0 ] || stop "suite $part: listed tests of $1 did not run"
}

listed() { # listed <package> <where>: how many ignored tests of it the list puts there
  awk -F '\t' -v p="$1" -v w="$2" '$1 == p && $4 == w' "$list" | wc -l
}

counted() { # counted: tests that the programs run so far hold, those that passed, failed and are ignored
  awk '{ n += $1 + $2 + $3 } END { print n + 0 }' "$AYW_TALLY"
}

# A crate without any test is named in virtax-no-tests.txt, and only such a crate is.
has_its_tests() { # has_its_tests <package> <what ran> <count before>
  local found=$(($(counted) - $3))
  if grep -qxF "$1" "$no_tests"; then
    [ "$found" = 0 ] || stop "suite $part: $1 is in virtax-no-tests.txt but has tests"
  elif [ "$found" = 0 ] && [[ $2 == all || $2 == lib* || $2 == bins1 ]]; then
    stop "suite $part: $1 has no test, and virtax-no-tests.txt does not name it"
  fi
}

not_run=0 tests=0 out_named=0 skip=()
for line in "${selected[@]}"; do
  read -r name what <<< "$line"
  before=$(counted) broke=0 skip=()
  while IFS=$'\t' read -r package _ test rate _; do
    [ "$package" = "$name" ] || continue
    skip+=(--skip "$test")
    out_named=$((out_named + 1))
    echo "suite $part: LEFT OUT by name, not run here: $name $test (failed $rate)"
  done <<< "$(left_rows)"
  while IFS=$'\t' read -r package _ test; do
    if [ "$package" = "$name" ]; then skip+=(--skip "$test"); fi
  done <<< "$(alone_rows)"
  # virtax-vmm's test of the requests kept in flight tells two memory regions apart by their inode
  # numbers (worker/vmm/src/vm/virtio/vhost_user.rs, set_region). ext4 gives a freed number out again at
  # once, tmpfs does not: on ext4 the test fails every time, so this crate's temporary files are in memory.
  if [ "$name" = virtax-vmm ]; then
    [ "$(findmnt -T /dev/shm -no FSTYPE)" = tmpfs ] || stop "suite $part: /dev/shm is not tmpfs, and virtax-vmm's tests need one"
    memory_tmp=$(mktemp -d /dev/shm/ayw-suite.XXXXXX)
    export TMPDIR=$memory_tmp
  else
    export TMPDIR=$first_tmp
  fi
  # Tests of fabric return at once, and say ok, where one of these programs is missing.
  if [ "$name" = virtax-fabric ]; then
    for program in ${AYW_FABRIC_TOOLS:-unshare nsenter ip}; do
      command -v "$program" > /dev/null || stop "suite $part: $program is not here, and tests of $name return at once without it"
    done
  fi
  # The worker's quarters and its tests that run alone start a program many times.
  built=''
  if [[ $what == bins* || $what == alone* ]]; then built=1; fi
  case $what in
    all)
      # A test may load a shared library that cargo test does not make, so such a crate is built first, as
      # virtax's own check does. Only such a crate: the build takes minutes.
      if loaded_by_tests "$name"; then ran cargo build --locked --package "$name"; fi
      ran cargo test --locked --no-fail-fast --package "$name" -- "${skip[@]}"
      ;;
    lib*)
      run_half "$name" "${what#lib}" --lib
      # The examples in the cluster's documentation run here, storage's with its other programs.
      if [ "$what" = lib1 ] && [ "$name" = virtax-cluster ]; then ran cargo test --locked --no-fail-fast --package "$name" --doc; fi
      ;;
    quarter*)
      found=$(programs_of "$name")
      run_programs "$name" "$(every "${what#quarter}" 4 "$(grep -vxF -- "--example $long" <<< "$found" || true)")"
      ;;
    engine*)
      found=$(programs_of "$name")
      if grep -qxF -- "--test $large" <<< "$found"; then
        run_half "$name" "${what#engine}" --test "$large"
      else
        echo "suite $part: $name has no test program called $large"
      fi
      ;;
    bins*)
      # The quarters are of the programs. A library of the worker, and the examples in its documentation,
      # run whole in the first quarter.
      if [ "$what" = bins1 ] && has_library "$name"; then
        made "$name"
        ran tests_of "$name" --lib "${skip[@]}"
        ran cargo test --locked --no-fail-fast --package "$name" --doc
      fi
      found=$(programs_of "$name")
      while read -r -a words; do
        MAY_BE_EMPTY=1 CUT=4 run_half "$name" "${what#bins}" "${words[@]}"
      done <<< "$found"
      ;;
    order)
      found=$(programs_of "$name")
      run_programs "$name" "$(grep -xF -- "--example $long" <<< "$found" || true)"
      ;;
    root | alone*) ;;
    others)
      found=$(programs_of "$name")
      run_programs "$name" "$(grep -vxF -- "--test $large" <<< "$found" || true)"
      ran cargo test --locked --no-fail-fast --package "$name" --doc
      ;;
  esac
  # One part of a cut crate runs its tests that run alone.
  # The worker's take minutes each, so they have a part.
  if [[ $what == all || $what == lib1 ]]; then run_alone "$name"; fi
  if [[ $what == alone* ]]; then run_alone "$name" "${what#alone}"; fi
  # Each crate has one of these three parts.
  if [[ $what == all || $what == lib1 || $what == bins1 ]]; then run_flushed "$name"; fi
  if [ "$broke" = 1 ]; then
    failed+=("$name")
    continue
  fi
  has_its_tests "$name" "$what" "$before"
  # What the usual run of this part holds, run or ignored: over all parts the sum is every test there is.
  echo "suite $part: $(($(counted) - before)) tests of $name in this part"
  tests=$((tests + $(counted) - before))
  rooted=$(rooted_rows | awk -F '\t' -v p="$name" '$1 == p' | wc -l)
  root=$(listed "$name" root)
  kvm=$(listed "$name" kvm)
  # A crate that runs in halves has no place for rows with root or /dev/kvm: say so, do not drop them.
  if [ "$what" != all ] && [ "$what" != root ]; then
    [ "$rooted" = 0 ] || stop "suite $part: $name has tests in as-root.txt and runs in parts"
    # Only the worker has a part for its tests with root; another cut crate with such a test would lose it.
    [ "$root$kvm" = 00 ] || [ "$name" = virtax-worker ] ||
      stop "suite $part: $name has tests for root or /dev/kvm and runs in parts"
    case $what in lib1 | bins1) not_run=$((not_run + $(listed "$name" 'not run'))) ;; esac
    continue
  fi
  if [ "$what" = all ]; then not_run=$((not_run + $(listed "$name" 'not run'))); fi
  if [ "${AYW_ROOT_TESTS:-}" != 1 ]; then
    not_run=$((not_run + root + kvm + rooted))
    continue
  fi
  if [ "$root" -gt 0 ]; then
    root_rows "$name"
    if [ "$broke" = 0 ]; then seen_ok "$name" root; fi
  fi
  if [ "$rooted" -gt 0 ]; then run_rooted "$name"; fi
  if [ "$kvm" -gt 0 ]; then
    kvm_rows "$name"
    seen_ok "$name" kvm
  fi
  if [ "$broke" = 1 ]; then failed+=("$name"); fi
done
echo "suite $part: $out_named tests left out by name (tests/ci/left-out.txt)"
[ ${#failed[@]} = 0 ] || stop "suite $part: tests failed in ${failed[*]}"

passed=$(awk '{ n += $1 } END { print n + 0 }' "$AYW_TALLY")
# A test that skipped itself said ok and checked nothing: it is named here, and it is a failure unless
# virtax-skips.txt allows it (a line: the test, a tab, why).
self=0 bad=0
while read -r word name why; do
  [ "$word" = SKIPPED ] || continue
  self=$((self + 1))
  name=${name%:}
  echo "SKIPPED $name: $why"
  awk -F '\t' -v t="$name" '$1 == t && $2 != "" { found = 1 } END { exit !found }' "$skips" || bad=$((bad + 1))
done < "$skipped"
[ "$bad" = 0 ] || stop "suite $part: $bad tests skipped themselves and virtax-skips.txt does not allow it"
echo "suite $part: ${#selected[@]} changed crates of virtax, $tests tests in this part, $((passed - self)) passed, $self skipped themselves, $not_run listed ignored tests not run here"
