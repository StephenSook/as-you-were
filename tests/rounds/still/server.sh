#!/usr/bin/env bash
# The part of tests/rounds/still.sh that runs inside the test server, in /root/still.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
[ "$(systemd-detect-virt)" != none ] || { echo 'this crashes the computer it runs on: only inside a virtual one' >&2; exit 2; }

case $1 in
  alone) # virtax's own services stay off from the next start on
    systemctl list-unit-files 'virtax*' --no-legend | while read -r unit state _; do
      [ "$state" != enabled ] || systemctl disable --quiet "$unit"
    done
    ;;
  module) # our kernel module in the place of virtax's own, with its answers in the kept region
    # shellcheck source=/dev/null
    . /var/lib/raise/areas
    [ ! -d /sys/module/virtax_host ] || rmmod virtax_host
    words=("still_at=$REGION_AT")
    if grep -q '^keep_at:' <<< "$(modinfo -p virtax_host.ko)"; then
      words=("keep_at=$REGION_AT" "keep_size=$REGION_SIZE")
    fi
    insmod virtax_host.ko "${words[@]}"
    ;;
  image) # image <first program>: the image with it, and the places that look has to look at
    # shellcheck source=/dev/null
    . /var/lib/raise/areas
    python3 -I - > look.places << 'PY'
# The dead Linux' memory, without what the second one runs in and without the lowest MiB, which the firmware uses.
ram, second = [], []
for line in open("/proc/iomem"):
    span, what = line.strip().split(" : ")
    start, end = (int(part, 16) for part in span.split("-"))
    if what == "Crash kernel":
        second.append((start, end + 1))
    elif what == "System RAM" and not line.startswith(" "):
        ram.append((max(start, 1 << 20), end + 1))
for start, end in ram:
    for a, b in sorted(second) + [(end, end)]:
        if start <= a <= end:
            low, high = (start + 4095) & ~4095, a & ~4095
            if high > low:
                print("ram", hex(low), hex(high - low))
            start = b
PY
    printf 'kept %#x %#x\nplant %#x 0\n' "$((REGION_AT))" "$((REGION_SIZE))" "$((REGION_AT + REGION_SIZE - (8 << 20)))" >> look.places
    { cat "$2.img"; cpio -o -H newc --quiet <<< look.places; } > second.img
    ;;
  stranger) # the card that nothing knows gets leave to write into memory
    for card in /sys/bus/pci/devices/*; do
      [ "$(cat "$card/vendor" "$card/device" | xargs)" != '0x1234 0x11e8' ] ||
        printf '\006' | dd of="$card/config" bs=1 seek=4 conv=notrunc status=none
    done
    ;;
  load)
    for _ in 1 2 3 4; do
      systemd-run --quiet bash -c 'while dd if=/dev/nvme0n1 of=/dev/null bs=1M iflag=direct status=none; do sleep 0; done'
    done
    systemd-run --quiet bash -c 'while dd if=/dev/zero of=/var/tmp/load bs=1M count=256 oflag=direct status=none; do sleep 0; done'
    for card in /sys/class/net/*; do
      [ "$(basename "$(readlink "$card/device/driver")")" = e1000e ] || continue
      ip address replace 192.168.76.15/24 dev "$(basename "$card")"
      ip link set "$(basename "$card")" up
    done
    ;;
  crash) # crash <processor> <deaf processor or -1> <deaf for how many ms, 0 is for ever>
    # shellcheck source=/dev/null
    . /var/lib/raise/areas
    exec taskset -c "$2" insmod plant/plant.ko at="$((REGION_AT + REGION_SIZE - (8 << 20)))" deaf="$3" deaf_ms="$4"
    ;;
esac
