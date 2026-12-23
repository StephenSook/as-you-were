#!/usr/bin/env bash
# A throwaway measurement of the four tests that move a machine between two workers, each alone:
#   late           the guest's thread is 50 ms late, and the stand-in vmm does not wait for it, as before
#   late-repaired  the same lateness, and the stand-in vmm waits
#   repaired       nothing added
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
at=virtax/worker/bin/src/work/tests
times=10
case $1 in
  late*)
    times=2
    sed -i 's|^\( *\)let (side, number, session) = open.take().expect("open");|\1std::thread::sleep(Duration::from_millis(50));\n&|' $at/two_workers.rs
    ;;
esac
[ "$1" != late ] || sed -i 's|while self.6.disks_open.lock|while false \&\& self.6.disks_open.lock|' $at.rs
git diff --stat
git diff | grep '^[+-]'
cd virtax || exit 1
cargo test --locked -p virtax-worker --bin virtax-worker --no-run
for name in a_disk_written_all_along_moves_six_times_and_the_record_holds_what_it_writes \
  a_move_undone_takes_the_machine_back_and_its_writes_go_on_with_their_places_held \
  a_disk_written_all_along_moves_through_a_raise_of_the_rules_and_the_record_holds_what_it_writes \
  a_disk_moved_while_its_destination_decides_from_before_each_switch_keeps_the_record_whole; do
  n=0
  for i in $(seq 1 "$times"); do
    s=$(date +%s)
    if cargo test --locked -p virtax-worker --bin virtax-worker -- "$name" > out.log 2>&1 && grep -q "test result: ok. 1 passed" out.log; then n=$((n + 1)); r=ok; else r=FAILED; fi
    echo "  $name run $i: $r, $(($(date +%s) - s)) s, $(grep -c 'the move is called off' out.log) moves called off in what it printed"
    [ "$r" = ok ] || grep -m4 -E "panicked|^error|the move is called off" -A1 out.log | cut -c1-700
  done
  echo "TIMED $1 $name: passed $n of $times"
done
