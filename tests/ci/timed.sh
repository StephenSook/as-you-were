#!/usr/bin/env bash
# A throwaway measurement: each test with a time limit alone, ten times, on unchanged virtax.
set -uo pipefail
lib=tests/ci
bash "$lib/tools.sh" zig bpf-linker pebble
sudo apt-get update -qq
sudo apt-get install -y -qq --no-install-recommends erofs-utils > /dev/null
sudo sysctl -qw net.ipv4.ip_unprivileged_port_start=0 net.core.devconf_inherit_init_net=1 net.ipv6.conf.default.accept_dad=0
(cd virtax && rustup toolchain install && cargo fetch --locked)
(cd virtax/worker/ebpf && rustup toolchain install)
(cd virtax/worker/images && GOTOOLCHAIN=local go mod download)
VIRTAX_KERNEL_HEADERS=$(bash "$lib/headers.sh")
export VIRTAX_KERNEL_HEADERS CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
cd virtax
if [ "$1" = order ]; then
  cargo test --locked -p virtax-cluster --example order --no-run
  for i in 1 2; do s=$(date +%s); cargo test --locked -p virtax-cluster --example order; echo "TIMED order run $i: exit $? after $(($(date +%s) - s)) s"; done
  exit 0
fi
ten() { # ten <package> <target words> <test name>
  local n=0 i s t=$(date +%s)
  for i in $(seq 1 10); do
    s=$(date +%s)
    # shellcheck disable=SC2086
    if cargo test --locked -p "$1" $2 -- "$3" > out.log 2>&1 && grep -q "test result: ok. 1 passed" out.log; then n=$((n + 1)); r=ok; else r=FAILED; fi
    echo "  $3 run $i: $r, $(($(date +%s) - s)) s"
    [ $r = ok ] || grep -m3 -A2 -E "panicked|^error" out.log | cut -c1-200
  done
  echo "TIMED $1 $3: passed $n of 10, $(($(date +%s) - t)) s in all"
}
case $1 in
  raise)
    cargo test --locked -p virtax-worker --bin virtax-worker --no-run
    ten virtax-worker '--bin virtax-worker' work::tests::two_workers::a_disk_written_all_along_moves_through_a_raise_of_the_rules_and_the_record_holds_what_it_writes
    ;;
  node)
    t=endpoint_host_tests::as_root_a_link_whose_card_is_missing_holds_nothing_up_and_comes_up_when_it_appears
    program=$(cargo test --locked -p virtax-install --no-run --message-format=json |
      python3 -c 'import json,sys
for line in sys.stdin:
    m = json.loads(line)
    if m.get("executable") and m.get("profile", {}).get("test"): print(m["executable"])' |
      while read -r p; do if "$p" --list 2> /dev/null | grep -q "^$t:"; then echo "$p"; fi; done)
    echo "program: $program"
    for how in alone beside; do
      n=0
      for i in $(seq 1 10); do
        if [ $how = alone ]; then sudo -n "$program" --exact "$t" > out.log 2>&1; else sudo -n "$program" as_root_ > out.log 2>&1; fi
        if grep -q "test $t ... ok" out.log; then n=$((n + 1)); r=ok; else r=FAILED; grep -m3 -A3 panicked out.log | cut -c1-200; fi
        echo "  $how run $i: $r"
      done
      echo "TIMED virtax-install $t $how: passed $n of 10"
    done
    ;;
esac
