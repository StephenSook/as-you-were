#!/usr/bin/env bash
# A throwaway measurement: the worker's tests for root, all in one program as the public suite runs them,
# unchanged virtax ("base") and the joined tree ("ours") in turns on one runner.
set -uo pipefail
lib=tests/ci
bash "$lib/tools.sh" zig bpf-linker pebble
sudo apt-get update -qq
sudo apt-get install -y -qq --no-install-recommends erofs-utils > /dev/null
sudo sysctl -qw net.ipv4.ip_unprivileged_port_start=0 net.core.devconf_inherit_init_net=1 net.ipv6.conf.default.accept_dad=0
VIRTAX_KERNEL_HEADERS=$(bash "$lib/headers.sh")
export VIRTAX_KERNEL_HEADERS CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
here=$PWD
mkdir -p out
declare -A program passed=([base]=0 [ours]=0)
for which in base ours; do
  cd "$here/$which/virtax" || exit 1
  { rustup toolchain install && cargo fetch --locked && (cd worker/ebpf && rustup toolchain install) &&
    (cd worker/images && GOTOOLCHAIN=local go mod download); } > /dev/null || exit 1
  CARGO_TARGET_DIR=$here/target-$which cargo test --locked -p virtax-worker --bin virtax-worker --no-run > "$here/out/build-$which.txt" 2>&1 || { tail -n 40 "$here/out/build-$which.txt"; exit 1; }
  file=$(grep -o 'Executable.*(\(.*\))' "$here/out/build-$which.txt" | sed 's/.*(\(.*\))/\1/' | tail -1)
  case $file in /*) ;; *) file=$PWD/$file ;; esac
  program[$which]=$file
done
times=30
for i in $(seq 1 "$times"); do
  order="base ours"
  [ $((i % 2)) = 1 ] || order="ours base"
  for which in $order; do
    log=$here/out/$which-$i.txt
    # Not one line of a test's own output goes away: what the network said is in it.
    (cd "$here/$which/virtax/worker/bin" && sudo -n "${program[$which]}" --ignored as_root) > "$log" 2>&1
    if grep -q "test result: ok. 5 passed" "$log"; then passed[$which]=$((passed[$which] + 1)); r=ok; else r=FAILED; fi
    echo "  $which run $i: $r, $(grep '^test result' "$log"), $(grep '^test .*FAILED' "$log" | sed 's/.*:://' | tr '\n' ' ') load $(cut -d' ' -f1 /proc/loadavg)"
  done
done
for which in base ours; do echo "TOGETHER $which: passed ${passed[$which]} of $times"; done
