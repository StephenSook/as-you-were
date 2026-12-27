#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# virtax's own tests of its monitor that need KVM, which no runner of GitHub's runs, each in a process of its own and
# set up as virtax's own scripts in worker/vmm/try set them up. With another guest or without a variable some of them
# fail on every tree, and say nothing about the monitor.
#
#   own.sh
#
# It needs root, KVM, virtax's kernel module, qemu-storage-daemon, erofs-utils, e2fsprogs and the network for the first
# run.
# RELEASED  a folder with virtax-guest-x86_64.tar.gz and SHA256SUMS of a release of virtax: its guest's kernel and module
# TREE      virtax's folder to test; the one of this repository otherwise
# CACHE     where virtax's worker/vmm/try/guest puts what it fetches; a new folder otherwise
# OUT       where the logs go; a new folder otherwise. results.txt in it is what is counted.
# ONLY      a word of the names of the tests to run; all otherwise
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
tree=$(cd "${TREE:-$here/../../virtax}" && pwd)
[ "$(id -u)" = 0 ] || { echo 'own.sh: it needs root, for KVM and a network of its own' >&2; exit 2; }
[ -e /dev/virtax-control ] || { echo "own.sh: virtax's kernel module is not loaded" >&2; exit 2; }
released=${RELEASED:?the folder of a release of virtax, with its guest and SHA256SUMS}
out=${OUT:-$(mktemp -d "${TMPDIR:-/tmp}/own.XXXXXX")}
cache=${CACHE:-$out/cache}
mkdir -p "$out/tmp" "$out/guest" "$cache"
echo "own.sh: everything is written to $out"

(cd "$released" && grep ' virtax-guest-x86_64.tar.gz$' SHA256SUMS | sha256sum --check --quiet)
tar -xzf "$released/virtax-guest-x86_64.tar.gz" -C "$out/guest" ./bzImage ./assets
"$tree/worker/vmm/try/guest" "$cache" > "$out/guest.log"
cp "$cache/root.ext4" "$out/guest/root.ext4"
# This one writes into the disk that it is given; the others copy it first.
cp "$cache/root.ext4" "$out/guest/boot.ext4"
# The two scripts whose machines need an init of their own have it in their text.
for script in comeback resize; do
  root=$out/guest/$script
  mkdir "$root"
  tar -xzf "$cache/alpine.tar.gz" -C "$root"
  sed -n "/<<'INIT'\$/,/^INIT\$/p" "$tree/worker/vmm/try/$script-on-worker" | sed '1d;$d' > "$root/init"
  grep -q '^echo "virtax-guest: up' "$root/init" || { echo "own.sh: $script-on-worker has no init" >&2; exit 1; }
  chmod 755 "$root/init"
  cp "$out/guest/assets/kernel/virtax_guest.ko" "$root/"
  mkfs.ext4 -q -F -L virtax-root -d "$root" "$root.ext4" 256M
done

cd "$tree"
cargo test --locked -p virtax-vmm --no-run --message-format=json-render-diagnostics \
  > "$out/tests.json" 2> "$out/tests.log" || { tail -20 "$out/tests.log" >&2; exit 1; }
python3 -I - "$out/tests.json" > "$out/programs" << 'PY'
import json, sys
for said in map(json.loads, open(sys.argv[1])):
    if said.get("executable") and said.get("profile", {}).get("test"):
        print("lib" if "lib" in said["target"]["kind"] else said["target"]["name"], said["executable"])
PY

net=own-$$
trap 'ip netns del "$net" 2> /dev/null; rm -rf "$out/tmp" "$out/guest"' EXIT
ip netns add "$net"
ip -n "$net" link set lo up
ip -n "$net" link add bridge0 type bridge
ip -n "$net" addr add 192.168.78.1/24 dev bridge0
ip -n "$net" link set bridge0 up
for tap in tap0 tap1; do
  ip -n "$net" tuntap add dev "$tap" mode tap multi_queue vnet_hdr
  ip -n "$net" link set "$tap" up
done

export VIRTAX_LOG=info VIRTAX_TRY_ASLEEP=20 VIRTAX_TRY_MODULE=1 VIRTAX_TRY_ADDRESS=192.168.78.2
export VIRTAX_TRY_HOST=192.168.78.1 VIRTAX_TRY_ASSETS=$out/guest/assets
VIRTAX_TRY_LIBRARY=$(cd "$out/guest/assets/init" && printf '%s\n' ????????????????????????????????????????????????????????????????)
export VIRTAX_TRY_LIBRARY
export VIRTAX_TRY_TAP=tap0 VIRTAX_TRY_SECOND_TAP=tap1 VIRTAX_TRY_TAPS=tap0,tap1 VIRTAX_TRY_BRIDGE=bridge0
export VIRTAX_TRY_TAP_BROADCAST=192.168.78.255
VIRTAX_TRY_STORAGE_DAEMON=$(command -v qemu-storage-daemon)
export VIRTAX_TRY_STORAGE_DAEMON
: > "$out/results.txt"
cd worker/vmm
while read -r program built; do
  export TMPDIR=$out/tmp VIRTAX_TRY_KERNEL=$cache/vmlinuz VIRTAX_TRY_ROOT=$out/guest/root.ext4
  case $program in
    comeback | resize) export VIRTAX_TRY_KERNEL=$out/guest/bzImage VIRTAX_TRY_ROOT=$out/guest/$program.ext4 ;;
    # A file on some drives has the number of the one that was deleted before it, and a test tells files by it.
    lib) export TMPDIR=/dev/shm ;;
    resized_inside) export VIRTAX_TRY_KERNEL=$out/guest/bzImage ;;
    boot) export VIRTAX_TRY_ROOT=$out/guest/boot.ext4 ;;
    carry | end | frozen | rejoin | replug | balloon) ;;
    # The others need another processor, a guest with programs of its own or an image from elsewhere, or take times,
    # or are not virtax's own.
    # saved_across lets the machine run on after its state was taken, and carries the state on over that memory.
    *) continue ;;
  esac
  "$built" --ignored --list --format terse > "$out/names"
  while read -r test; do
    # A helper is started by the test that needs it; one of ours only takes times.
    [[ $test == *"${ONLY:-}"* && $test != helper_* && $test != *a_file_takes_so_long* ]] || continue
    # Each starts as if none had run: a test moves the machine's connection from one tap to the other.
    ip -n "$net" link set tap1 nomaster
    ip -n "$net" link set tap0 master bridge0
    ip -n "$net" neigh flush dev bridge0
    log=$out/$program-${test//:/_}.log
    code=0
    ip netns exec "$net" timeout 300 "$built" --ignored --exact "$test" --nocapture > "$log" 2>&1 < /dev/null || code=$?
    # A name that no test has says "ok" too.
    grep -aqE '^test result: ok\. 1 passed' "$log" || [ "$code" != 0 ] || code='no test ran'
    [ "$code" = 0 ] && said=ok || said="FAILED ($code)"
    echo "$program $test $said" | tee -a "$out/results.txt"
  done < <(sed -n 's/: test$//p' "$out/names")
done < "$out/programs"

ok=$(grep -c ' ok$' "$out/results.txt" || [ $? = 1 ])
all=$(wc -l < "$out/results.txt")
echo "own.sh: $ok of $all"
[ "$all" -gt 0 ] && [ "$ok" = "$all" ]
