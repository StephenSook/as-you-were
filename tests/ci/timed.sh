#!/usr/bin/env bash
# A throwaway measurement: one test that moves a machine between two workers, unchanged virtax ("base")
# and this tree ("ours") in turns on one runner. "waits": the stand-in vmm waits for the guest's queue
# to stop before it gives its state; "as-before": it does not, as in unchanged virtax.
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
case $1 in
  six) name=a_disk_written_all_along_moves_six_times_and_the_record_holds_what_it_writes ;;
  undone) name=a_move_undone_takes_the_machine_back_and_its_writes_go_on_with_their_places_held ;;
  rules) name=a_disk_written_all_along_moves_through_a_raise_of_the_rules_and_the_record_holds_what_it_writes ;;
  destination) name=a_disk_moved_while_its_destination_decides_from_before_each_switch_keeps_the_record_whole ;;
esac
[ "$2" = waits ] || export AB_NO_WAIT=1
here=$PWD
mkdir -p out
declare -A at=([base]=$here/base/virtax [ours]=$here/virtax) passed=([base]=0 [ours]=0)
# A target folder for each: cargo names what it builds by the path below the workspace, so two trees in one folder take
# each other's crates for their own.
for which in base ours; do
  (cd "${at[$which]}" && CARGO_TARGET_DIR=$here/target-$which cargo test --locked -p virtax-worker --bin virtax-worker --no-run) || exit 1
done
df -h . | tail -1
times=15
for i in $(seq 1 "$times"); do
  order="base ours"
  [ $((i % 2)) = 1 ] || order="ours base"
  for which in $order; do
    log=$here/out/$which-$i.txt
    s=$(date +%s)
    if (cd "${at[$which]}" && CARGO_TARGET_DIR=$here/target-$which cargo test --locked -p virtax-worker --bin virtax-worker -- --nocapture "$name") > "$log" 2>&1 &&
      grep -q "test result: ok. 1 passed" "$log"; then passed[$which]=$((passed[$which] + 1)); r=ok; else r=FAILED; fi
    echo "  $1 $2 $which run $i: $r, $(($(date +%s) - s)) s, $(grep -c 'the move is called off' "$log") called off, load $(cut -d' ' -f1 /proc/loadavg) $(grep -h PROBE "$log" | tr '\n' ' ') $(grep -c 'error: Locked' "$log") locked"
  done
done
for which in base ours; do echo "TIMED $1 $2 $which: passed ${passed[$which]} of $times"; done
