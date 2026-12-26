#!/usr/bin/env bash
# The part of tests/rounds/still.sh that runs inside the test server, in /root/still.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
[ "$(systemd-detect-virt)" != none ] || { echo 'this crashes the computer it runs on: only inside a virtual one' >&2; exit 2; }

case $1 in
  build) # what is made for a kernel, for the one that runs here: our two modules and the images of the second Linux
    make -C plant
    # A server without a worker has no virtax_host, and gets none from us.
    module=()
    if [ "$(bash tree/raise/install/role.sh)" = machines ]; then
      [ -e kernel/virtax_host.ko ] || make -C kernel
      cp kernel/virtax_host.ko .
      module=(--module virtax_host.ko)
    fi
    for first in raise-first first-*; do
      bash tree/raise/image/build.sh --first "$first" --out "$first.img" "${module[@]}" --add image
    done
    # One where a card cannot be taken off the bus: another first program sees to that and then starts the usual one.
    mkdir stuck
    cp raise-first plant/stuck.ko stuck/
    cp plant/stuck-first stuck/init
    { cat raise-first.img; (cd stuck && find . -mindepth 1 | cpio -o -H newc --quiet); } > stuck.img
    [ ! -e virtax_host.ko ] || modinfo -F vermagic virtax_host.ko
    ;;
  network) # lane net's program and its unit where the installer puts them: here there is no list of what was made together
    cp raise-net /usr/lib/raise/
    cp raise-net.service /usr/lib/raise/units/
    ;;
  alone) # virtax's own services stay off from the next start on
    systemctl list-unit-files 'virtax*' --no-legend | while read -r unit state _; do
      [ "$state" != enabled ] || systemctl disable --quiet "$unit"
    done
    ;;
  module) # our kernel module in the place of virtax's own, with the words that the installer wrote for it
    [ ! -d /sys/module/virtax_host ] || rmmod virtax_host
    # shellcheck disable=SC2046 # the line is a list of words
    insmod virtax_host.ko $(sed -n 's/^options virtax_host //p' /etc/modprobe.d/raise.conf)
    ./raise-state arm
    ;;
  image) # image <first program> [<file to lay over it> <its text>]...: the image with it, and where look has to look
    # The kernel to load is there. arm.sh does the same, because a start can leave the server without this drive.
    bash /usr/lib/raise/boot.sh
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
    [ $((REGION_SIZE)) = 0 ] ||
      printf 'kept %#x %#x\nplant %#x 0\n' "$((REGION_AT))" "$((REGION_SIZE))" "$((REGION_AT + REGION_SIZE - (8 << 20)))" >> look.places
    first=$2 over=$(mktemp -d)
    shift 2
    while [ $# -ge 2 ]; do mkdir -p "$over/$(dirname "$1")"; printf '%s' "$2" > "$over/$1"; shift 2; done
    # What comes later counts, also over what the loader puts in front.
    { cat "$first.img"; cpio -o -H newc --quiet <<< look.places; (cd "$over" && find . -mindepth 1 | cpio -o -H newc --quiet); } > second.img
    rm -r -- "$over"
    ;;
  watchdogs) # both watchdogs of this server strike in 60 s, unless somebody winds them
    modprobe iTCO_wdt
    modprobe i6300esb
    for watchdog in /dev/watchdog[0-9]*; do
      systemd-run --quiet --unit "wind-$(basename "$watchdog")" python3 -I -c '
import fcntl, struct, sys, time
dog = open(sys.argv[1], "wb", buffering=0)
fcntl.ioctl(dog, 0xC0045706, struct.pack("i", 60))
while True:
    dog.write(b"1")
    time.sleep(5)' "$watchdog"
    done
    sleep 1
    grep -H . /sys/class/watchdog/watchdog*/{identity,state,timeout}
    ;;
  mounted) # how often the kept disk was mounted since it was last looked through, from its own record
    dumpe2fs -h /dev/pmem0 2> /dev/null | sed -n 's/^Mount count: *//p'
    ;;
  mounts) # from now on each start writes that down before it looks through the disk, which sets the count to nothing
    mkdir -p /etc/systemd/system/raise-keep.service.d
    cat > /etc/systemd/system/raise-keep.service.d/still.conf << 'UNIT'
[Service]
ExecStartPre=-/bin/bash -c 'modprobe nd_pmem; for _ in {1..100}; do [ ! -b /dev/pmem0 ] || break; sleep 0.1; done; bash /root/still/server.sh mounted > /run/still.mounted'
UNIT
    systemctl daemon-reload
    ;;
  kept) # [<boot id>|this]: a folder for the disks of machines in /keep that is of that boot, or none any more
    # ignored: there may be none.
    find /keep/storage -delete 2> /dev/null || true
    [ $# -lt 2 ] || { mkdir -m 700 /keep/storage; echo "${2/#this/$(cat /proc/sys/kernel/random/boot_id)}" > /keep/storage/life; sync; }
    ;;
  table) # what a reader of this Linux' memory has to know of it, and where the IOMMU finds its table of devices, read from
    # its own register
    python3 -I - << 'PY'
import mmap, struct
notes, build = open("/sys/kernel/notes", "rb").read(), ""
while notes:
    name, length, kind = struct.unpack_from("<3I", notes)
    value = 12 + (name + 3 & ~3)
    if (kind, notes[12:16]) == (3, b"GNU\0"):
        build = notes[value : value + length].hex()
    notes = notes[value + (length + 3 & ~3) :]
begins, = (line.split()[0] for line in open("/proc/kallsyms") if line.split()[2] == "_stext")
open("known", "w").write(f"{build} 0x{begins}\n")
print("known before the crash", build, "0x" + begins)
list = open("/sys/firmware/acpi/tables/IVRS", "rb").read()
place, = struct.unpack_from("<Q", list, 48 + 8)
with open("/dev/mem", "rb") as memory:
    registers = mmap.mmap(memory.fileno(), 4096, prot=mmap.PROT_READ, offset=place)
    print("table before the crash", hex(struct.unpack_from("<Q", registers)[0] & 0xFFFFFFFFFF000))
PY
    ;;
  old) # <area> <seed>: in the second Linux, what of the dead one's memory is in use, and whether its areas can be read
    for card in /sys/bus/pci/devices/*; do
      # The second network card: this Linux has no driver for it.
      [ "$(cat "$card/vendor" "$card/device" | xargs)" = '0x8086 0x10d3' ] || continue
      bus() { echo "bus $1: $(($(od -An -tu2 -j4 -N2 "$card/config") >> 2 & 1))"; }
      echo "card $(basename "$card") driver $([ -e "$card/driver" ] && basename "$(readlink "$card/driver")" || echo none)"
      bus 'after the first program'
      echo 'old: first'
      ./raise old && echo 'old: whole'
      printf '\006' | dd of="$card/config" bs=1 seek=4 conv=notrunc status=none
      bus 'given back'
      echo 'old: second'
      ./raise old && echo 'old: whole'
      bus 'after raise old'
    done
    read -r build begins < known
    ./raise read "$build" "$begins" "$2" $((8 * 4096)) > area
    python3 -I - "$3" << 'PY'
import struct, sys
seed, ALL = int(sys.argv[1]), (1 << 64) - 1
def word(page, number):
    x = (seed + (page * 512 + number) * 0x9E3779B97F4A7C15) & ALL
    x = ((x ^ (x >> 30)) * 0xBF58476D1CE4E5B9) & ALL
    return x ^ (x >> 27)
area = open("area", "rb").read()
right = [struct.unpack_from("<512Q", area, at * 4096) == tuple(word(1007 - at, n) for n in range(512)) for at in range(8)]
print(f"area: {sum(right)} of {len(area) // 4096} pages as they were marked")
PY
    try() { echo "$1: $(./raise read "$2" "$3" "$4" "$5" 2>&1 > again && cmp -n "$5" area again && echo 'read as before')"; }
    try 'one byte more' "$build" "$begins" "$2" $((8 * 4096 + 1))
    try 'as another build' "${build%?}" "$begins" "$2" 4096
    try 'as another start' "$build" 0xffffffff81000000 "$2" 4096
    mkdir -p /run/raise
    echo 'by a test' > /run/raise/given
    try 'with the mark' "$build" "$begins" "$2" 4096
    rm /run/raise/given
    # Then this Linux uses memory of the dead one in each way that there is.
    end=$(python3 -I - << 'PY'
import struct
with open("/proc/vmcore", "rb") as core:
    entries = [core.read(56) for _ in range(struct.unpack_from("<H", core.read(64), 56)[0])]
print(max(sum(struct.unpack_from("<QQ", entry, 24)) for entry in entries))
PY
)
    insmod plant/give.ko at="$end"
    for way in pages named crash added managed; do
      echo "$way" > /sys/module/give/parameters/way
      try "used: $way" "$build" "$begins" "$2" 4096
    done
    echo "raise old then: $(./raise old | tail -n 1)"
    dmesg | grep 'give: '
    echo "leave for the disks of boot $(cat /run/virtax/storage/raised)"
    # ignored: a server without an IOMMU says nothing of one.
    dmesg | grep -i 'AMD-Vi' || true
    ;;
  further) # in the second Linux: all processors and the dead one's memory for this one, and a place for the next
    for processor in /sys/devices/system/cpu/cpu[0-9]*/online; do
      echo 1 > "$processor" || echo "no $processor"
    done
    mkdir -p /run/raise
    echo 'by a test' > /run/raise/given
    # shellcheck source=/dev/null
    . /var/lib/raise/areas
    python3 -I - $((SECOND_MIB << 20)) > next.place << 'PY'
# Every whole block of the dead one's memory that this Linux does not have. The highest ones in a row below 4 GiB are
# for the next. This Linux' own place lies between them, and at every start somewhere else, so in a server as small as this
# one there may be less than the installer asked for: 512 MiB are enough for the small programs of these rounds.
import struct, sys
from pathlib import Path
MEMORY = Path("/sys/devices/system/memory")
asked, block = int(sys.argv[1]), int((MEMORY / "block_size_bytes").read_text(), 16)
free = []
with open("/proc/vmcore", "rb") as core:
    for _ in range(struct.unpack_from("<H", core.read(64), 56)[0]):
        kind, _, _, _, at, _, there, _ = struct.unpack("<IIQQQQQQ", core.read(56))
        if kind == 1:
            free += range(-(-at // block) * block, (at + there) // block * block, block)
free = [at for at in free if at and not (MEMORY / f"memory{at // block}").exists()]
sizes = range(asked // block * block, (512 << 20) - 1, -block)
rows = (range(at, at + size, block) for size in sizes for at in sorted(free, reverse=True) if at + size <= 1 << 32)
place = next((row for row in rows if set(row) <= set(free)), None)
assert place, [hex(at) for at in free]
(MEMORY / "auto_online_blocks").write_text("online")
for at in free:
    if at not in place:
        (MEMORY / "probe").write_text(hex(at))
print(hex(place[0]), len(place) * block)
PY
    read -r place size < next.place
    # In this Linux only that is what was asked for.
    sed "s/^SECOND_MIB=.*/SECOND_MIB=$((size >> 20))/" /var/lib/raise/areas > /run/raise/areas
    mount --bind /run/raise/areas /var/lib/raise/areas
    insmod plant/next.ko at="$place" size="$size" resource="0x$(sed -n 's/ . crashk_res$//p' /proc/kallsyms)"
    # And over the rest too: this Linux has never written to most of it.
    python3 -I - << 'PY'
import mmap
from pathlib import Path
PIECE, LEFT = 64 << 20, 384 << 20
taken = []
while int(Path("/proc/meminfo").read_text().split("MemAvailable:")[1].split()[0]) << 10 > LEFT + PIECE:
    taken.append(mmap.mmap(-1, PIECE))
    taken[-1].write(b"\xcc" * PIECE)
print("written over:", len(taken) * PIECE >> 20, "MiB")
PY
    echo "processors $(nproc), memory $(sed -n 's/^MemTotal: *//p' /proc/meminfo), the next place:$(grep 'Crash kernel' /proc/iomem)"
    ;;
  monitors) # how the two stand-ins for monitors are, while the server's own system does what it does every day
    show() {
      local name beats file socket kvm tun kept signals number group
      sleep 1
      for name in placed loose; do
        read -r beats file socket kvm tun kept signals number < "/run/still/$name" || { echo "$1 $name is gone"; continue; }
        # ignored: without a group it is gone, and count.py wants one.
        group=$(sed -n 's/^0:://p' "/proc/$((10#$number))/cgroup" || true)
        echo "$1 $name beats $((10#$beats)) file $((10#$file)) socket $((10#$socket)) kvm $((10#$kvm)) tun $((10#$tun))" \
          "kept $((10#$kept)) signals $((10#$signals)) group $group"
      done
    }
    # ignored: it is only waited for. A server where some unit failed is as good here.
    systemctl is-system-running --wait || true
    show start
    show later
    systemctl daemon-reload
    show reload
    systemctl daemon-reexec
    show reexec
    # The service whose group one of them is in, set as virtax sets its worker.
    printf '[Service]\nExecStart=/bin/sleep infinity\nKillMode=process\n' > /run/systemd/system/still-monitors.service
    systemctl daemon-reload
    for what in start restart stop; do
      systemctl "$what" still-monitors.service
      show "service-$what"
    done
    ;;
  dumps) # a dump tool is switched on again behind the back of the one who loaded the second Linux
    systemctl unmask kdump-tools.service
    systemctl enable kdump-tools.service
    # The crash comes a moment later, and what is not on the drive by then has not happened.
    sync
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
  crash) # crash <processor> <deaf processor or -1> <deaf for how many ms, 0 is for ever> [oops=1 | oops=2]
    # shellcheck source=/dev/null
    . /var/lib/raise/areas
    at=0
    [ $((REGION_SIZE)) = 0 ] || at=$((REGION_AT + REGION_SIZE - (8 << 20)))
    exec taskset -c "$2" insmod plant/plant.ko region="$((REGION_AT))" at="$at" deaf="$3" deaf_ms="$4" "${@:5}"
    ;;
esac
