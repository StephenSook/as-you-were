#!/usr/bin/env bash
# A throwaway run: tests of the worker in the tree beside this one. timed.sh <filters> <not empty: then all of them and the linter>
set -uo pipefail
lib=tests/ci
bash "$lib/tools.sh" zig bpf-linker pebble
sudo apt-get update -qq
sudo apt-get install -y -qq --no-install-recommends erofs-utils > /dev/null
sudo sysctl -qw net.ipv4.ip_unprivileged_port_start=0 net.core.devconf_inherit_init_net=1 net.ipv6.conf.default.accept_dad=0
VIRTAX_KERNEL_HEADERS=$(bash "$lib/headers.sh")
export VIRTAX_KERNEL_HEADERS CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
out=$PWD/out
mkdir -p "$out"
cd tree/virtax || exit 1
rustup toolchain install
(cd worker/ebpf && rustup toolchain install)
(cd worker/images && GOTOOLCHAIN=local go mod download)
bad=0
look() { # <name> <command>: what failed, and the end of it
  local name=$1
  shift
  "$@" > "$out/$name.txt" 2>&1
  local c=$?
  [ "$c" = 0 ] || bad=1
  echo "== $name: exit $c, load $(cut -d' ' -f1 /proc/loadavg)"
  grep -E '^test .* FAILED$|^test result|^error' "$out/$name.txt" | head -40
  grep -E "^thread .* panicked at" -A3 "$out/$name.txt" | head -60
}
look build cargo test --locked -p virtax-worker --bin virtax-worker --no-run
[ "$bad" = 0 ] || exit 1
# shellcheck disable=SC2086 # several filters
look some cargo test --locked -p virtax-worker --bin virtax-worker -- $1
look vx cargo test --locked -p virtax-cli --test machine
if [ -n "$2" ]; then
  look vx-all cargo test --locked -p virtax-cli
  look vx-clippy cargo clippy --locked -p virtax-cli --all-targets -- -D warnings
  look all cargo test --locked -p virtax-worker --bin virtax-worker -- --skip two_workers
  look clippy cargo clippy --locked -p virtax-worker --all-targets -- -D warnings
fi
exit "$bad"
