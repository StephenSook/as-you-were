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
  storage)
    cargo test --locked -p virtax-storage --test engine --test server --no-run
    ten virtax-storage '--test engine' a_place_kept_for_a_put_and_found_here_as_another_layers_keeps_what_that_layer_writes
    ten virtax-storage '--test engine' a_follower_reading_ahead_reads_again_from_the_checkpoint_when_its_log_is_given_back
    ten virtax-storage '--test server' a_machine_writing_through_the_stop_neither_stalls_nor_holds_the_stop
    ;;
  control)
    cargo test --locked -p virtax-control --test usage_reports --no-run
    ten virtax-control '--test usage_reports' a_cluster_whose_receiver_refuses_works_as_always
    ;;
  worker)
    cargo test --locked -p virtax-worker --bin virtax-worker --no-run
    for t in a_wait_for_what_the_storage_server_says_makes_no_view_of_the_cluster \
      a_disk_moved_while_its_destination_decides_from_before_each_switch_keeps_the_record_whole \
      a_disk_written_all_along_moves_through_a_raise_of_the_rules_and_the_record_holds_what_it_writes \
      a_disk_written_all_along_moves_six_times_and_the_record_holds_what_it_writes; do
      ten virtax-worker '--bin virtax-worker' "$t"
    done
    ;;
esac
