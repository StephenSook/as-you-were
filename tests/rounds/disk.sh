#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Linux x86_64 with KVM, built-in virtio-blk and ext4, static BusyBox.
# Run plain on the control revision, protected on the write-through revision.
set -euo pipefail
cd "$(dirname "$0")/../../virtax"
mode=${1:?plain or protected}
[[ $mode == plain || $mode == protected ]]
out=$(mktemp -d "${CARGO_TARGET_DIR:-/tmp}/disk.$mode.XXXXXXXX")
echo "results $out"
kernel=${KERNEL:-/boot/vmlinuz-$(uname -r)}
n=${BLOCKS:-20000}
[[ $n =~ ^[1-9][0-9]*$ ]]
cargo test --locked -p virtax-storage --test server --no-run --message-format=json-render-diagnostics > "$out/build"
exe=$(python3 -I - "$out/build" <<'PY'
import json, sys
with open(sys.argv[1]) as f:
    binary, = [x["executable"] for x in map(json.loads, f)
               if x.get("executable") and x["target"]["name"] == "server"]
print(binary)
PY
)
root=$out/initramfs
mkdir -p "$root"/{dev,proc,sys,tmp,data,bin} "$out/bench"
cp "$(command -v busybox)" "$root/bin/busybox"
ln -s busybox "$root/bin/sh"
strip -o "$root/round" "$exe"
ldd "$exe" > "$out/links"
awk '/=> \// {print $3} /^[[:space:]]*\// {print $1}' "$out/links" > "$out/libs"
while read -r lib; do cp -L --parents "$lib" "$root"; done < "$out/libs"
args=(--ignored --exact durability::disk_round --nocapture)
ROUND_MODE=latency ROUND_ROOT="$out/bench" ROUND_COUNT="$n" "$exe" "${args[@]}" > "$out/latency" 2>&1
grep "WRITE_NS n=$n " "$out/latency"
cat > "$root/init" <<'INIT'
#!/bin/sh
set -eu
/bin/busybox --install -s /bin
export PATH=/bin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
grep -qw disk_round_guest /proc/cmdline
test "$$" = 1
mount -t ext4 /dev/vda /data
export ROUND_ROOT=/data
if [ "$ROUND_MODE" = write ]; then
    echo "planting guest panic after $ROUND_COUNT flushes"
    /round --ignored --exact durability::disk_round --nocapture --quiet --test-threads=2 | while IFS= read -r line; do
        echo "$line"
        if [ "$line" = "FLUSHED $ROUND_COUNT" ]; then
            echo c > /proc/sysrq-trigger
        fi
    done
    exit 1
fi
/round --ignored --exact durability::disk_round --nocapture
echo "reader finished"
poweroff -f
INIT
chmod 755 "$root/init"
(cd "$root" && find . -print0 | cpio --null -o -H newc) > "$out/initrd"
truncate -s 24G "$out/data.raw"
mkfs.ext4 -q -F "$out/data.raw"
boot() {
    timeout 120 qemu-system-x86_64 -enable-kvm -cpu host -smp 2 -m 1536 -nodefaults \
        -display none -no-reboot -serial stdio -nic none -kernel "$kernel" -initrd "$out/initrd" \
        -append "console=ttyS0 quiet panic=1 disk_round_guest ROUND_MODE=$1 ROUND_COUNT=$n" \
        -drive "file=$out/data.raw,format=raw,if=virtio,cache=writeback" > "$out/$1" 2>&1
}
boot write
grep -aF "FLUSHED $n" "$out/write"
grep -aF "planting guest panic" "$out/write"
grep -aE "Kernel panic.*sysrq" "$out/write"
boot read
grep -aF "reader finished" "$out/read"
grep -aE "CHECK answered=$n lost=[0-9]+" "$out/read" > "$out/count"
cat "$out/count"
lost=$(sed -E 's/^.*lost=([0-9]+).*$/\1/' "$out/count")
[[ $lost =~ ^[0-9]+$ ]]
if [[ $mode == plain ]]; then
    (( lost > 0 ))
else
    (( lost == 0 ))
fi
