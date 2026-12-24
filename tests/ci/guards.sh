#!/usr/bin/env bash
# A throwaway run: one guard of the worker broken at a time, and which tests see it. guards.sh <part> <of>
set -uo pipefail
lib=tests/ci
bash "$lib/tools.sh" zig bpf-linker pebble
sudo apt-get update -qq
sudo apt-get install -y -qq --no-install-recommends erofs-utils > /dev/null
sudo sysctl -qw net.ipv4.ip_unprivileged_port_start=0 net.core.devconf_inherit_init_net=1 net.ipv6.conf.default.accept_dad=0
VIRTAX_KERNEL_HEADERS=$(bash "$lib/headers.sh")
export VIRTAX_KERNEL_HEADERS CARGO_INCREMENTAL=1 CARGO_PROFILE_DEV_DEBUG=0
export OUT=$PWD/out TESTS='protection raised written standing not_back second_linux known cleared older'
mkdir -p "$OUT"
here=$PWD
cd tree/virtax || exit 1
rustup toolchain install
(cd worker/ebpf && rustup toolchain install)
(cd worker/images && GOTOOLCHAIN=local go mod download)
cargo test --locked -p virtax-worker --bin virtax-worker --no-run > "$OUT/build.txt" 2>&1 || { tail -30 "$OUT/build.txt"; exit 1; }
of=$2
# The control, with nothing changed, is in every part.
numbers=$(python3 -c "import sys; k, of = map(int, sys.argv[1:]); print(0, *[n for n in range(1, 112) if n % of == k])" "$1" "$of")
# shellcheck disable=SC2086 # several numbers
python3 "$here/tests/ci/mutate6.py" "$PWD" $numbers | tee "$OUT/table.txt"
