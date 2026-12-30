#!/usr/bin/env bash
# The part of tests/rounds/still.sh that runs inside the test server, in /root/still.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
again() { # in the second Linux, what raise-next does there on a real server before `raise grow`, and nobody else in this one
  for processor in /sys/devices/system/cpu/cpu[0-9]*/online; do
    echo 1 > "$processor" || echo "no $processor"
  done
  ./raise-state arm
}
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
    echo "memory: $(sed -n 's/^MemTotal: *//p' /proc/meminfo), processors $(nproc)"
    python3 -I plant/grown.py lists
    # The Linux after the next one reads it too, and a crash loses what is not on the drive yet.
    python3 -I plant/grown.py ram ram.json
    sync ram.json
    [ ! -d /sys/module/virtax_host ] || rmmod virtax_host
    # shellcheck disable=SC2046 # the line is a list of words
    insmod virtax_host.ko $(sed -n 's/^options virtax_host //p' /etc/modprobe.d/raise.conf)
    python3 -I plant/door.py absent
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
    [ "${LOOK:-}" != kept ] || : > look.places
    [ $((REGION_SIZE)) = 0 ] ||
      printf 'kept %#x %#x\nplant %#x 0\n' "$((REGION_AT))" "$((REGION_SIZE))" "$((REGION_AT + REGION_SIZE - (8 << 20)))" >> look.places
    first=$2 over=$(mktemp -d)
    shift 2
    while [ $# -ge 2 ]; do mkdir -p "$over/$(dirname "$1")"; printf '%s' "$2" > "$over/$1"; shift 2; done
    # What comes later counts, also over what the loader puts in front.
    { cat "$first.img"; cpio -o -H newc --quiet <<< look.places; (cd "$over" && find . -mindepth 1 | cpio -o -H newc --quiet); } > second.img
    # The next second Linux is made of it too, and a crash loses what is not on the drive yet.
    sync second.img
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
  zeros) # zeros machine | zeros file: the words for plant.ko that have the firmware's list name a place in a page of the
    # stand-in for a machine, or in a file in /keep
    # shellcheck source=/dev/null
    . /var/lib/raise/areas
    rm -f /keep/still.zeros
    python3 -I - "$2" $((REGION_AT)) $((REGION_SIZE)) << 'PY'
import fcntl, mmap, os, struct, sys
PAGE, ALL, INTO = 4096, (1 << 64) - 1, 0x120
where, at, size = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
if where == "machine":
    # As plant.h has it, for the first word of page 7 of region.c.
    x = (int(open("/proc/sys/kernel/random/boot_id").read().split("-")[0], 16) + 7 * 512 * 0x9E3779B97F4A7C15) & ALL
    x = ((x ^ (x >> 30)) * 0xBF58476D1CE4E5B9) & ALL
    first = struct.pack("<Q", x ^ (x >> 27))
    with open("/dev/mem", "rb") as memory:
        kept = mmap.mmap(memory.fileno(), size, prot=mmap.PROT_READ, offset=at)
    place, = (at + page for page in range(0, size, PAGE) if kept[page : page + 8] == first)
else:
    file = os.open("/keep/still.zeros", os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
    os.write(file, b"\xcc" * PAGE)
    os.fsync(file)
    # Its only piece, as the file system says it (FS_IOC_FIEMAP), counted from where its drive begins in memory.
    told = bytearray(struct.pack("<QQIIII", 0, PAGE, 1, 0, 1, 0) + bytes(56))
    fcntl.ioctl(file, 0xC020660B, told)
    _, block, length = struct.unpack_from("<QQQ", told, 32)
    assert struct.unpack_from("<I", told, 20) == (1,) and length >= PAGE, told
    with open("/dev/pmem0", "rb") as drive:
        drive.seek(block)
        assert drive.read(PAGE) == b"\xcc" * PAGE, "this is not where the file lies"
    place = int(open("/sys/block/pmem0/device/resource").read(), 0) + block
print(f"tables={open('/sys/firmware/efi/config_table').read().strip()} zeros={place + INTO:#x}")
PY
    sync
    ;;
  zeroed) # what became of that file
    [ -e /keep/still.zeros ] || { echo 'file: none'; exit; }
    python3 -I - << 'PY'
INTO = 0x120 # as in "zeros" above
file = open("/keep/still.zeros", "rb").read()
others = [at for at, byte in enumerate(file) if byte != 0xCC]
elsewhere = [at for at in others if not INTO <= at < INTO + 16]
print(f"file: {len(file)} bytes, others {len(others)}, elsewhere {len(elsewhere)}, zeros from {INTO:#x} on {file[INTO : INTO + 16].count(0)}")
PY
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
  further) # in the second Linux: all processors for this one, and then `raise grow`, looked at from outside
    again
    insmod plant/memory.ko
    # ignored: count.py reads what it says.
    python3 -I plant/door.py refuses || true
    ./raise old | tee /dev/stderr | python3 -I plant/grown.py before grown.json
    echo "too early: $(./raise arm --image second.img | head -n 1)"
    python3 -I plant/lists.py begin
    ./"${2:-raise}" grow --image second.img
    python3 -I plant/lists.py end
    ./"${2:-raise}" grow --image second.img > once-more.txt
    echo "once more: $(head -n 1 once-more.txt)"
    # Over everything that this Linux has got. The rest stays for the programs that run.
    echo 64 > /sys/module/memory/parameters/fill
    python3 -I plant/grown.py after grown.json ram.json
    echo "processors $(nproc), the next place:$(grep 'Crash kernel' /proc/iomem | xargs echo)"
    ;;
  broken) # broken program <step> | broken kernel <function>:<which call of it> | broken skipped <the same> | broken after -
    # `raise grow` with a crash in the middle, or after all of it
    again
    # Nothing of the dead Linux is looked at in these: their maps are of another start.
    LOOK=kept bash server.sh image raise-first look.how 'older real /dev/vda1'
    said() { # What the server says of itself, again and again, on the console: that one outlives the crash.
      while :; do
        if ./raise loaded > /dev/null 2>&1; then echo 'still: protected: yes'; else echo 'still: protected: no'; fi > /dev/kmsg
        sleep 0.05
      done
    }
    said &
    sleep 1
    code=0
    case $2 in
      program) RAISE_CRASH_AT=$3 ./raise-crash-at grow --image second.img || code=$? ;;
      kernel)
        insmod plant/halt.ko at="${3%:*}" times="${3#*:}"
        ./raise grow --image second.img || code=$?
        ;;
      skipped)
        insmod plant/halt.ko at="${3%:*}" times="${3#*:}" skip=1
        ./raise grow --image second.img || code=$?
        ;;
      after) ./raise grow --image second.img || code=$? ;;
    esac
    # A place that was never met ends in a crash too, which does not count as the planted one.
    if [[ $2 = after || $2 = skipped ]]; then echo 'planted by a test: after all of it'; else echo "still: $3 was never met"; fi > /dev/kmsg
    echo "still: raise grow ended with $code" > /dev/kmsg
    # ignored: its reasons, when it does not call itself protected now, are what is wanted.
    ./raise loaded || true
    sleep 3
    echo c > /proc/sysrq-trigger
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
    for number in 1 2 3 4; do
      systemd-run --quiet --collect --unit "still-load-$number" bash -c 'while dd if=/dev/nvme0n1 of=/dev/null bs=1M iflag=direct status=none; do sleep 0; done'
    done
    systemd-run --quiet --collect --unit still-load-5 bash -c 'while dd if=/dev/zero of=/var/tmp/load bs=1M count=256 oflag=direct status=none; do sleep 0; done'
    for card in /sys/class/net/*; do
      [ "$(basename "$(readlink "$card/device/driver")")" = e1000e ] || continue
      ip address replace 192.168.76.15/24 dev "$(basename "$card")"
      ip link set "$(basename "$card")" up
    done
    ;;
  rate) # rate <seconds> <port>: how much the same load as in busy gets from this drive and this card
    python3 -I plant/busy.py work "$2" 192.168.76.2 "$3" /dev/nvme0n1
    ;;
  fewer) # fewer <seconds> <port> <turns>: the load of rate for each turn, without the other loads (alone) or beside them, with
    # so many processors as the turn says: 3+alone 4+beside. Nothing is judged by it
    python3 -I plant/how.py settings /dev/nvme0n1
    has=$(nproc)
    processors() { # processors <how many>: only a Linux that has all of them is asked for less, so each number is there
      for ((number = 1; $(nproc) != $1 && number < has; number++)); do
        echo $((number < $1)) > "/sys/devices/system/cpu/cpu$number/online"
      done
    }
    for turn in "${@:4}"; do
      # A Linux that woke on another processor than the server started with cannot start that one, and there it has one less.
      [ "${turn%+*}" -le "$has" ] || continue
      processors "${turn%+*}"
      if [ "${turn#*+}" = alone ]; then
        systemctl stop 'still-load-*'
        pkill -STOP -x cat || true # ignored: what the login takes in stands still, when there is one
      fi
      sleep 2
      echo "with $(nproc) processors, ${turn#*+}:"
      python3 -I plant/how.py beside python3 -I plant/busy.py work "$2" 192.168.76.2 "$3" /dev/nvme0n1 | sed 's/^/  /'
      if [ "${turn#*+}" = alone ]; then
        python3 -I plant/how.py speed /dev/nvme0n1 | sed 's/^/  /'
        pkill -CONT -x cat || true # ignored: as above
        bash "$0" load
      fi
    done
    processors "$has"
    ;;
  busy) # busy <seconds> <port>: more load on the drive and on the second card, whose bytes are looked at. Then the pieces again
    # that nobody may get
    complaints() { dmesg | grep -cE 'AMD-Vi: Event logged|IO_PAGE_FAULT|DMAR: .*fault|I/O error|NETDEV WATCHDOG|nvme.*(timeout|controller is down)' || true; } # ignored: 0 is an answer
    before=$(complaints)
    # This test may have made the kept region anew since raise grow.
    python3 -I plant/grown.py anew grown.json busy.json
    python3 -I plant/busy.py work "$2" 192.168.76.2 "$3" /dev/nvme0n1
    echo "kernel: $(($(complaints) - before)) lines about a refused access, a drive or a card"
    python3 -I plant/grown.py held busy.json
    ;;
  crash) # crash <processor> <deaf processor or -1> <deaf for how many ms, 0 is for ever> [oops=1 | oops=2]
    # shellcheck source=/dev/null
    . /var/lib/raise/areas
    at=0
    [ $((REGION_SIZE)) = 0 ] || at=$((REGION_AT + REGION_SIZE - (8 << 20)))
    exec taskset -c "$2" insmod plant/plant.ko region="$((REGION_AT))" at="$at" deaf="$3" deaf_ms="$4" "${@:5}"
    ;;
esac
