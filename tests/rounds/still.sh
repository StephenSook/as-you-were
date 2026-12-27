#!/usr/bin/env bash
# Does the second Linux go on only when nobody else can write any more? A server crashes for real, again and again, and
# in some rounds one of its processors is made deaf to the stop signal first. Then no machine may go on, and the reason
# has to be on the console: nothing at all is written, not even in /keep, because that processor could be at work there.
# In every other round it has to be in /keep after the restart, and on the server's own drive too when nobody else can write.
#
#   still.sh run <n> <folder> [<rounds> [<kind>...]]   rounds of each kind (default 4) on server n of tests/qemu/server.sh,
#                                                      raw output into the new folder. The server's disk is thrown away.
#   still.sh loads <n> <folder>                        when the loader says that server n is protected, and when not;
#                                                      without a crash (still/loads.sh)
#   still.sh steps <n> <folder> [<step>...]            the server crashes a second time in the middle of `raise grow`, at each
#                                                      of its steps. It has to come back, or to have said before that it
#                                                      is not protected (still/steps.txt)
#   still.sh check <folder>                            what the raw output shows, counted again from the files
#
# The kinds, and what has to come out:
#   whole           everything as it should be, under full load: it goes on, no page is written by anybody else, and
#                   virtax's module finds the region of kept memory again that it had given out before the crash
#   oops            it dies of a wrong write in an interrupt, which goes into the crash path without a word of a panic:
#                   as whole
#   program         it dies of a wrong write in a program's call to the kernel, which alone would only end that program:
#                   as whole
#   memory          a page of its memory breaks, and it dies of that: as whole, and `raise grow` takes nothing back and says
#                   why. The page is broken in name only, so a second Linux that reads it does not die of it here
#   less            one processor was switched off before: it goes on with the others
#   deaf            one processor never hears the stop signal: nothing goes on, the processor is named, and the kept disk
#                   is not opened
#   late            one hears it only after 1.5 s: it goes on with nobody writing, or it does not go on
#   stranger        a card that is not on the loader's list may write: nothing goes on, the card is named
#   stuck           a card stays on the bus whatever the second Linux does: nothing goes on, the card is named,
#                   and virtax's module was not loaded
#   switches        the server runs with mitigations=off and a processor without AVX2 on its kernel line, which changes
#                   what KVM offers to machines: the second Linux offers the very same. And with no-kvmclock, so that it
#                   measures its time counter as a real server does: the second Linux goes on with that number
#   other           the second Linux has KVM set in another way: nothing goes on, the difference is named
#   layout          the second Linux loads virtax's module with another room for the crash path: it finds nothing there
#   unused          the kept memory says that nothing is in it
#   device          the image has nothing for /dev/vhost-net: nothing goes on, the device is named
#   disks           what lies in /keep for the disks of machines is of another boot: nothing goes on, both are named
#   words           what goes on with the machines ends badly and has written down why, far too long: the server's own
#                   system finds the beginning of that as the reason, in one line
#   counters        performance counters run on every processor when it dies, as Linux uses them to see that one hangs, and the
#                   second Linux ends when a counter that it does not know runs over: all processors work for 40 s in it
#   watchdog        two watchdogs of the hardware strike in 60 s: the server is still up 170 s later. The first
#                   program ends what goes on after 180 s, and the chipset's watchdog counts twice
#   system          the server's own system starts in the second Linux: it is still up ten minutes later, although
#                   a dump tool is installed on this server
#   restart         the server's own system in the second Linux is told to restart, and a driver hangs in it: the watchdog of
#                   the hardware ends that after two minutes, or after twice that: the one of the chipset counts twice
#   twice           the server's own system starts in the second Linux. `raise grow` takes the dead one's memory there and
#                   loads the next one: each MiB of the first one's memory is there again or is accounted for, and all of
#                   it can be written over without a change in kept memory or in what devices still use (still/grown.py).
#                   Then it crashes in turn, in rounds with an odd number into the very image that `raise grow` loaded, and
#                   in the others into one that `raise arm` put there after it. This crash is counted on its own, as
#                   `again`: as whole, and the line that the third Linux got has each word once. That one grows too.
#                   With ONCE=1 nothing grows, and after its one crash the server is restarted
#   monitors        two programs that were started before the server's own system go on beside it: all the time they
#                   open by name a file and a socket of their own, /dev/kvm, /dev/net/tun and a file in /keep, get no
#                   signal and stay in the control group that they were put into
#   old             only with IOMMU=amd-iommu: the second Linux has no driver for the second network card. `raise old` names
#                   what the IOMMU still uses of the dead Linux' memory, with the page tables of that card, and takes
#                   the bus from the card when somebody has given it back; an area of single pages can be read, by a
#                   reader that knows this very start, and only until this Linux uses memory of the dead one itself
#   CONTROL-deaf    as deaf, with the check taken out of the first program: it goes on beside a processor that writes
#   CONTROL-monitors the change to the server's own system goes round the programs that run, as switch_root does it:
#                   these names have to be gone for them
#   CONTROL-cards   as whole, but the cards are left alone: it goes on beside a network card that writes
#   CONTROL-clock   as whole, with no-kvmclock, but the loader does not hand on how fast the time counter runs: the
#                   second Linux measures another number, and with it the clocks of machines would run
#   CONTROL-watchdog  as watchdog, but nobody takes them over: they strike
#   CONTROL-grow    only with IOMMU=amd-iommu: as twice, but `raise grow` takes what devices still use too. That has to be
#                   seen: these pages are given out and written over
#   CONTROL-zeros   only with UEFI: as whole, but nothing keeps the second Linux from writing 16 zeros over the place that the
#                   firmware's list names. They have to be seen, in a page of kept memory or in a file in /keep
#   CONTROL-system  as system, but the dump tool is switched on again: it restarts the server
#   CONTROL-restart as restart, but the server hangs: in one round the kernel stops the watchdog before the drivers, as it
#                   does by itself, and in the next one nothing starts it again after systemd has stopped it
# A control has to go wrong. If it does not, the test cannot see what it is there for.
#
# With KEEPS=connections the server is only an ingress node, which keeps no machines and has no module of virtax. There the
# dead kernel's own count says whether every processor stopped, and the kinds are: whole oops less deaf late stranger
# CONTROL-deaf. RAISE_NET names the built program that keeps the list of the network, and CONTROL the number of a second
# server, for virtax's control node (the one after n).
#
# CPUS is the number of processors (4, as `less` needs it). UEFI names the folder with OVMF_CODE_4M.fd and
# OVMF_VARS_4M.fd (Ubuntu's package ovmf): the server starts with that firmware. Before each crash the firmware's list is
# changed then: it names a place in the kept memory of the stand-in for a machine, or in a file in /keep, as the one where the
# first Linux' image is written down. Linux writes zeros there when it looks for its image, and no later Linux may do that.
#
# No real machine runs in these rounds: a small program (still/look.c) stands where they would go on.
# Exit code: 0 all as it has to be, 1 it is not, 2 a round is not complete or not valid.
# HOST_MODULE names a virtax_host.ko that is built already, for the kernel of the test server; without it zig has to be
# on the PATH. Which kernel the computer outside has does not matter: what is made for a kernel is made in the server.
# REGION is the size of the kept region in GiB (1). IOMMU=amd-iommu or IOMMU=intel-iommu gives the server one, which
# then stands between the memory and the second network card and the drive. SECOND is what the second Linux gets, in MiB
# (as much as raise/install/size.sh asks for), and MEM the server's memory without the region (7168). With HOLE=1 one MiB in
# the middle of the server's memory is broken, as the firmware says it of some, and nobody may ever get that.
# With NODES=2 the server has two nodes, and memory has to come back to the one that it belongs to.
# With LOAD the drive and the second network card are at full load for so many seconds between `raise grow` and the crash after
# it, in twice. Each byte has to come back as it was sent, and what nobody may get has to stay as it was. The same load goes
# over both for as long before the first crash, and after it at least half of that has to get through in a second.
# FEWER="<turns>" with it measures more, before the first crash and after it, and nothing is judged by that (fewer.txt): the settings of
# this Linux, and the same load for each turn, as "4+beside 3+beside 3+alone": with so many processors, beside the other loads or alone.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../.." && pwd)
kinds=(whole oops program memory less deaf late stranger stuck switches other layout unused device disks words counters watchdog system restart twice monitors CONTROL-deaf CONTROL-cards CONTROL-clock CONTROL-watchdog CONTROL-system
  CONTROL-monitors CONTROL-restart)
[ "${IOMMU:-}" != amd-iommu ] || kinds+=(old CONTROL-grow)
[ -z "${UEFI:-}" ] || kinds+=(CONTROL-zeros)
keeps=${KEEPS:-machines}
[ "$keeps" = machines ] || kinds=(whole oops less deaf late stranger CONTROL-deaf)
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/still.sh" >&2; exit 2; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" >&2; }

build() { # build <folder>: what the server gets, made from this tree. What is made for a kernel is made in the server.
  local to=$1 cargo=${CARGO:-cargo} release control
  mkdir -p "$to/plant" "$to/image/raise" "$to/tree" "$to/kernel"
  cp "$here"/still/* "$to/plant/"
  "${CC:-cc}" -O2 -Wall -Wextra -Werror -static -o "$to/image/next" "$to/plant/look.c" "$to/plant/region.c"
  ln -s next "$to/image/mount"
  # raise takes no image without it. What goes on after the checks here looks for no drive.
  echo '{"mounts": [{"at": "/"}], "cards": [], "drivers": []}' > "$to/image/raise/next.json"
  "${CC:-cc}" -O2 -Wall -Wextra -Werror -static -o "$to/plant/stuck-first" "$to/plant/stuck-first.c"
  cp "$repo/raise/image/devices" "$to/image/look.devices"
  (cd "$repo" && cp -R --parents raise/install raise/image raise/net/{image.sh,raise-net.service} virtax/worker/storage/systemd "$to/tree/")

  if [ "$keeps" != machines ]; then
    mkdir "$to/image/bin"
    cp "${RAISE_NET:?names the program that keeps the list of the network}" "$to/raise-net"
    cp "$to/raise-net" "$to/image/bin/"
    cp "$repo/raise/net/raise-net.service" "$to/"
  elif [ -n "${HOST_MODULE:-}" ]; then
    cp "$HOST_MODULE" "$to/kernel/virtax_host.ko"
  else
    cp -R "$repo/virtax/worker/kernel/." "$to/kernel/"
    # As virtax's package of the module has it: what it is made from.
    source=$(cd "$to/kernel" && find . -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1)
    printf '#include <linux/module.h>\nMODULE_INFO(virtax_source, "%s");\n' "$source" > "$to/kernel/version.h"
    # shellcheck disable=SC2046 # the file is a list of words
    (cd "$to/kernel" && zig $(grep -v '^#' zig-as-c) -femit-bin=host.c zig/host.zig) > "$to/zig.txt" 2>&1 ||
      { tail -5 "$to/zig.txt" >&2; exit 2; }
  fi

  release=${CARGO_TARGET_DIR:-$repo/raise/target}/x86_64-unknown-linux-musl/release
  cd "$repo/raise"
  for control in go-on-anyway leave-cards move-root; do
    "$cargo" build --release --locked --quiet -p raise-first --features "control-$control"
    cp "$release/raise-first" "$to/first-$control"
  done
  for control in measure-again stop-watchdog take-used crash-at write-zeros; do
    "$cargo" build --release --locked --quiet -p raise-arm --features "control-$control"
    cp "$release/raise" "$to/raise-$control"
  done
  "$cargo" build --release --locked --quiet
  cp "$release/raise-first" "$release/raise" "$release/raise-state" image/build.sh image/devices "$to/"
  cd "$OLDPWD"
}

on() { server ssh "$n" "$@"; }

back() { # back <boot id>: wait until another Linux than this one can be logged in to
  local id
  for _ in $(seq 240); do
    # ignored: most of these ask while the server is away.
    id=$(on cat /proc/sys/kernel/random/boot_id 2> /dev/null || true)
    [ -z "$id" ] || [ "$id" = "$1" ] || return 0
    sleep 0.5
  done
  echo 'the server did not come back' >&2
  exit 2
}

restart() { # restart [--force]: and wait until the server is back. With --force it stops nothing in order before
  local before
  before=$(on cat /proc/sys/kernel/random/boot_id)
  # ignored: the login ends with its server, and back sees whether it went.
  on "systemctl reboot ${1:-}" || true
  back "$before"
}

setup() { # a new server with our areas in force, the test's files in /root/still and virtax's own services switched off
  local more sizes=(--keep 1 ${SECOND:+--second "$SECOND"}) own=()
  truncate -s 1G "$work/drive.img"
  # A network card whose driver is not in the second Linux, a drive, and a card that nothing knows (edu).
  more="${IOMMU:+-device $IOMMU }-netdev user,id=side,net=192.168.76.0/24,hostfwd=udp:127.0.0.1:$port-192.168.76.15:9 -device e1000e,netdev=side"
  more+=" -drive file=$work/drive.img,if=none,id=drive,format=raw -device nvme,serial=1,drive=drive -device edu"
  # A server with two nodes: half of the memory and of the processors for each.
  [ -z "${NODES:-}" ] || for node in 0 1; do
    more+=" -object memory-backend-ram,id=node$node,size=$(((${MEM:-7168} + region * 1024) / 2))M"
    more+=" -numa node,nodeid=$node,cpus=$((node * cpus / 2))-$(((node + 1) * cpus / 2 - 1)),memdev=node$node"
  done
  # Two watchdogs that really restart the server: one on a card, and the one in the chipset.
  more+=" -device i6300esb -global ICH9-LPC.noreboot=false -action watchdog=reset"
  if [ -n "${UEFI:-}" ]; then
    cp "$UEFI/OVMF_VARS_4M.fd" "$work/"
    more+=" -drive if=pflash,format=raw,readonly=on,file=$UEFI/OVMF_CODE_4M.fd -drive if=pflash,format=raw,file=$work/OVMF_VARS_4M.fd"
  fi
  if [ "$keeps" = machines ]; then
    sizes+=(--region "$region")
    server down "$n"
    server up "$n" --fresh --virtax release --mem $((${MEM:-7168} + region * 1024)) --cpus "$cpus" --qemu "$more"
  else
    own=(raise-net raise-net.service)
    bash "$here/../qemu/ingress.sh" "$n" "${CONTROL:-$((n + 1))}" --mem 8192 --cpus "$cpus" --qemu "$more"
  fi
  cp "$here/still/server.sh" "$here/still/loads.sh" "$work/"
  tar -C "$work" -c tree server.sh loads.sh build.sh devices kernel plant image raise raise-first raise-state first-go-on-anyway \
    first-leave-cards first-move-root raise-measure-again raise-stop-watchdog raise-take-used raise-crash-at raise-write-zeros \
    "${own[@]}" | on 'mkdir -p /root/still && tar -x -C /root/still'
  on 'bash /root/still/server.sh build' > "$out/build.txt" 2>&1 || { tail -5 "$out/build.txt" >&2; exit 2; }
  # Only these look at a dump tool, and the packages of that day are not always to be had.
  if [[ " ${kinds[*]} " = *system\ * ]]; then
    on 'apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -y -q kdump-tools' > "$work/apt.txt" 2>&1 ||
      { tail -5 "$work/apt.txt" >&2; exit 2; }
  fi
  on "bash /root/still/tree/raise/install/install.sh ${sizes[*]}" > "$out/install.txt"
  if [ "$keeps" = machines ]; then
    # What this test loads has to be the only thing that uses the module and the kept memory.
    on 'bash /root/still/server.sh alone'
  else
    on 'bash /root/still/server.sh network'
  fi
  on 'bash /root/still/server.sh mounts'
  [ -z "${HOLE:-}" ] || on "echo 'GRUB_CMDLINE_LINUX=\"\$GRUB_CMDLINE_LINUX memmap=1M%0x30500000-1+5\"' \
    > /etc/default/grub.d/zzy-hole.cfg; update-grub" > /dev/null 2>&1
  restart
  [ -z "${HOLE:-}" ] || on 'grep "^30500000-305fffff : Unusable memory" /proc/iomem'
  on 'findmnt -n /keep' > /dev/null || { echo '/keep is not mounted after the installation' >&2; exit 2; }
}

round() { # round <kind> <number>
  local kind=$1 number=$2 to=$out/$1-$2 crash=$(($2 % cpus)) deaf=-1 late=0 first=raise-first boot from running flood hole
  local over='' way='' raise=raise khz end order loaded_by=arm zeros=''
  mkdir "$to"
  case $kind in
    deaf | late | CONTROL-deaf) deaf=$(((crash + 1 + number % (cpus - 1)) % cpus)) ;;
  esac
  [ "$kind" != CONTROL-monitors ] || first='first-move-root'
  case $kind in
    late) late=1500 ;;
    CONTROL-deaf) first='first-go-on-anyway' ;;
    CONTROL-cards) first='first-leave-cards' ;;
    CONTROL-clock)
      raise='raise-measure-again'
      again 'no-kvmclock'
      ;;
    stuck) first='stuck' ;;
    switches)
      on '/root/still/raise processor' > "$work/usual.txt"
      again 'mitigations=off clearcpuid=avx2 no-kvmclock'
      # ignored: there have to be differences, and count.py reads them.
      on '/root/still/raise processor' | diff "$work/usual.txt" - > "$to/switched.txt" || true
      ;;
    # What the loader writes down, with one setting turned round: the second Linux then really has another KVM.
    other) over="raise/kvm \"\$(/root/still/raise processor | sed -E 's/^(kvm_(amd|intel)\.nested)=.*/\1=0/')\"" ;;
    layout) over="raise/host \"\$(cd /sys/module/virtax_host/parameters &&
      printf 'virtax_host.keep_at=%s\nvirtax_host.keep_size=%s\nvirtax_host.keep_room=33554432' \$(cat keep_at keep_size))\"" ;;
    unused) way='unused=1' ;;
    device) over="modules/vhost_net ''" ;;
    oops) way='oops=1' ;;
    program) way='oops=2' ;;
    memory) way='oops=3' over="look.how 'real /dev/vda1'" ;;
    words) over="look.how say" ;;
    counters)
      over="look.how 'work 40'"
      on 'sysctl -q kernel.nmi_watchdog=1; dmesg | grep "NMI watchdog: " | tail -n 1' > "$to/counters.txt"
      ;;
    watchdog) over="look.how 'stay 170'" ;;
    CONTROL-watchdog) over="look.how 'stay 170' raise/watchdogs ''" ;;
    CONTROL-restart) [ $((number % 2)) = 0 ] || raise='raise-stop-watchdog' ;;&
    CONTROL-zeros) raise='raise-write-zeros' ;;
    system | CONTROL-system | restart | CONTROL-restart | twice | CONTROL-grow) over="look.how 'real /dev/vda1'" ;;
    *monitors) over="look.how 'monitor real /dev/vda1'" ;;
    old) over="look.how 'leave e1000e real /dev/vda1'" ;;
    less) crash=0; on "echo 0 > /sys/devices/system/cpu/cpu$((1 + number % (cpus - 1)))/online" ;;
  esac
  case $kind in
    *watchdog) on 'bash /root/still/server.sh watchdogs' > "$to/watchdogs.txt" ;;
    # The second Linux finds it so on the server's drive.
    *restart) on 'systemctl mask raise-watchdog.service; sync' ;;
  esac
  if [ "$kind" = again ]; then
    # Here the second Linux runs. virtax's module is there already, and it has one processor less when the crash was not
    # on the one that a server starts with.
    crash=$((number % (cpus - 1)))
    if [ $((number % 2)) = 1 ]; then
      # It crashes into what `raise grow` loads. Where the dead Linux' memory is cannot be said before that, so of that one
      # only the marked pages are looked at. In the other rounds the image is made after it, and all of that memory is.
      loaded_by=grow
      on "/root/still/image/next region; LOOK=kept bash /root/still/server.sh image $first look.mark grow-$number look.how 'real /dev/vda1'"
    fi
    on 'bash /root/still/server.sh further' > "$to/further.txt"
    on 'cat /run/raise/load.json' > "$to/load.json"
    over="look.mark arm-$number look.how 'real /dev/vda1'"
  elif [ "$keeps" = machines ]; then
    on 'bash /root/still/server.sh module' > "$to/first.txt"
  fi
  if [ "$loaded_by" = grow ]; then
    khz=$to/further.txt
  else
    [ "$keeps" != machines ] || on '/root/still/image/next region'
    on "bash /root/still/server.sh image $first $over"
    on "/root/still/$raise arm --image /root/still/second.img" > "$to/arm.txt"
    khz=$to/arm.txt
  fi
  khz=$(sed -n 's/^line: .* tsc_early_khz=\([0-9]*\) .*/\1/p' "$khz")
  # What this Linux has measured, from its own log: only a server that does not get the rate from the computer below.
  on 'dmesg' | sed -n 's/.*Refined TSC clocksource calibration: \([0-9]*\)\.\([0-9]*\) MHz.*/\1\2/p' > "$to/measured.txt"
  [ "$kind" != CONTROL-system ] || on 'bash /root/still/server.sh dumps'
  # Another card may write from now on, and the loader has not seen it.
  [ "$kind" != stranger ] || on 'bash /root/still/server.sh stranger'
  # Full load on the drives and on the main network card, and a few packets a second to the other one.
  on 'bash /root/still/server.sh load'
  server ssh "$n" 'cat > /dev/null' < /dev/zero > /dev/null 2>&1 &
  flood=$!
  if [ "$kind" = again ] && [ -n "${LOAD:-}" ]; then
    on "bash /root/still/server.sh busy $LOAD $port" > "$to/busy.txt" 2>&1 || true # ignored: count.py reads how far it came
    [ -z "${FEWER:-}" ] || on "bash /root/still/server.sh fewer $LOAD $port $FEWER" > "$to/fewer.txt" 2>&1 || true # ignored: nothing is judged by it
  elif [ "$kind" = twice ] && [ -n "${LOAD:-}" ]; then
    sleep 2
    on "bash /root/still/server.sh rate $LOAD $port" > "$to/busy.txt" 2>&1 || true # ignored: and here too
    [ -z "${FEWER:-}" ] || on "bash /root/still/server.sh fewer $LOAD $port $FEWER" > "$to/fewer.txt" 2>&1 || true # ignored: nothing is judged by it
  else
    sleep 2
  fi
  # A stand-in for the storage server, which writes there in which boot it runs.
  case $kind in
    old) on 'bash /root/still/server.sh kept this' ;;
    disks) on 'bash /root/still/server.sh kept another-boot' ;;
  esac
  if [ "$kind" = old ]; then
    on 'bash /root/still/server.sh table' > "$to/old.txt"
    # For the second Linux only: this one has its driver already.
    on 'echo "blacklist e1000e" > /etc/modprobe.d/still.conf; sync'
  fi
  if [ "$kind" = again ]; then
    on 'cat /run/raise/load.json' > "$to/crash.load.json"
    # It reads the pieces back that the kernel holds, and compares their hashes.
    on '/root/still/raise loaded; echo "ends with $?"' > "$to/held.txt"
  fi
  if [ -n "${UEFI:-}" ]; then
    zeros='file'
    [ "$keeps" != machines ] || [ $((number % 2)) = 0 ] || zeros=machine
    on "bash /root/still/server.sh zeros $zeros" > "$to/zeros.txt"
    way+=" $(cat "$to/zeros.txt")"
  fi
  running=$(on nproc)
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  on 'bash /root/still/server.sh mounted' > "$to/mounts.txt"
  hole=$(on 'if grep -q "memmap=[^ ]*%" /proc/cmdline; then echo true; else echo false; fi')
  from=$(server console "$n" --size)
  [ "$kind" != memory ] || breaks "$from" > "$work/breaks.txt" 2>&1 &
  # Beside the wait for the next Linux: this login never ends in order, and on a slow computer it takes some seconds before
  # the crash is ordered.
  timeout 60 bash "${SERVER:-$here/../qemu/server.sh}" ssh "$n" "bash /root/still/server.sh crash $crash $deaf $late $way" \
    > /dev/null 2>&1 < /dev/null &
  order=$!
  back "$boot"
  # ignored: it may have ended with the server.
  kill "$order" 2> /dev/null || true
  # ignored: and so may this one.
  kill "$flood" 2> /dev/null || true
  case $kind in
    *system) stays "$to" 600 ;;
    *restart) restarts "$to" "$([ "$kind $((number % 2))" != 'CONTROL-restart 0' ] || echo out)" > "$to/restart.txt" ;;
    old) old "$from" >> "$to/old.txt" 2>&1 ;;
    *monitors) monitors > "$to/monitors.txt" 2>&1 ;;
  esac
  # Addresses and hashes of public certificates look like secrets to a scanner. Apart from that it is kept as it came.
  end=$(cat "$to/restart.end" 2> /dev/null || server console "$n" --size)
  # In a file first: whoever writes into a pipe that is closed early ends with an error, and with it the whole test.
  server console "$n" --from "$from" > "$to/console.all"
  head -c $((end - from)) "$to/console.all" | tr -d '\r' |
    sed -E "s/([0-9]{1,3}\.){3}[0-9]{1,3}/(address)/g; s/(X\.509 cert '.*: )[0-9a-f]{40}'/\1(hash)'/" > "$to/console.txt"
  rm -f "$to/restart.end" "$to/console.all"
  on 'cat /run/still.mounted' >> "$to/mounts.txt"
  # ignored: an empty file says that nothing was written down, and count.py judges that.
  on "grep -F '$boot' /keep/raise/wakes.jsonl" > "$to/wake.jsonl" || true
  # The last of them is not there before a second Linux has written it.
  on 'stat -c %a /keep /keep/raise /keep/raise/wakes.jsonl 2> /dev/null | xargs' > "$to/modes.txt"
  [ -z "$zeros" ] || on 'bash /root/still/server.sh zeroed' > "$to/zeroed.txt"
  # ignored: only some kinds have it.
  on 'cat /var/lib/virtax/raised/last.json' > "$to/last.json" 2> /dev/null || true
  # What the dead Linux could still write to its disk about programs that died before the crash.
  # ignored: in most kinds none died.
  on "journalctl -k -o cat _BOOT_ID=${boot//-/} | grep segfault" > "$to/segfaults.txt" || true
  printf '{"kind":"%s","keeps":"%s","processors":%s,"crash":%s,"deaf":%s,"boot":"%s","khz":%s,"hole":%s,"loaded_by":"%s","load":%s,"uefi":%s,"zeros":"%s","writers":1,"utc":"%s"}\n' \
    "$kind" "$keeps" "$running" "$crash" "$deaf" "$boot" "${khz:-null}" "$hole" "$loaded_by" "${LOAD:-0}" "$([ -n "${UEFI:-}" ] && echo true || echo false)" "$zeros" "$(date -u +%FT%TZ)" > "$to/round.json"
  # ignored: whatever becomes of this Linux then, it is given what is not its own.
  [ "$kind" != CONTROL-grow ] || on 'bash /root/still/server.sh further raise-take-used' > "$to/further.txt" 2>&1 || true
  if [ "$kind" = memory ]; then
    # shellcheck disable=SC2016 # for the server
    on 'cd /root/still; for what in "grow --image second.img" loaded; do grep MemTotal /proc/meminfo; ./raise $what; done
      grep MemTotal /proc/meminfo' > "$to/further.txt" 2>&1 || true # ignored: count.py reads what each of them says.
  fi
  # What the second Linux left out has no name in this one.
  # ignored: count.py reads how far it came.
  [ "$kind" != again ] || on 'bash /root/still/server.sh further' > "$to/third.txt" 2>&1 || true
  # ignored: the round says here how it went, and at the end all are counted.
  python3 -I "$here/still/count.py" "$to" || true
  case $kind in
    disks | old) on 'bash /root/still/server.sh kept' ;;
    switches | CONTROL-clock) again '' ;;
    # The tool has loaded its own second Linux since the restart, and raise arm takes nobody else's away. The next crash
    # comes a moment later.
    CONTROL-system) on 'systemctl disable --quiet kdump-tools.service; bash /usr/lib/raise/dumps.sh off; kexec -p -u; sync' ;;
    twice) if [ -n "${ONCE:-}" ]; then restart --force; else round again "$number"; fi ;;
    CONTROL-grow | again | memory) restart --force ;;
  esac
}

breaks() { # breaks <place on the console>: the page that the server names there after that is broken now
  local page='' end=$((SECONDS + 20))
  until [ -n "$page" ]; do
    [ "$SECONDS" -lt "$end" ] || return 1
    sleep 0.1
    page=$(server console "$n" --from "$1" | tr -d '\r' |
      sed -n 's/.*planted by a test: broken memory at \(0x[0-9a-f]*\), on processor \([0-9]*\)$/\2:\1/p')
  done
  server crash "$n" --by "memory:$page"
}

again() { # again <words>: restart the server with these words on its kernel line, or without them
  if [ -n "$1" ]; then
    on "echo 'GRUB_CMDLINE_LINUX=\"\$GRUB_CMDLINE_LINUX $1\"' > /etc/default/grub.d/zzz-still.cfg"
  else
    on 'rm /etc/default/grub.d/zzz-still.cfg'
  fi
  on 'update-grub' > /dev/null 2>&1
  restart
  [ -z "$1" ] || on "grep -qw '$1' /proc/cmdline"
}

old() { # old <place on the console>: what `raise` finds in the dead Linux' memory. Then back to a server that started as usual.
  local area
  area=$(server console "$n" --from "$1" | tr -d '\r' | sed -n 's/.*planted: an area at \(0x[0-9a-f]*\) .*, seed \([0-9]*\)$/\1 \2/p')
  # ignored: count.py reads what it says.
  on "bash /root/still/server.sh old $area" || true
  on 'rm /etc/modprobe.d/still.conf'
  restart
}

monitors() { # how the two programs beside the server's own system are, also when it ends
  # ignored: count.py reads what it says.
  on 'bash /root/still/server.sh monitors' || true
  restart
}

restarts() { # restarts <folder> [out]: how long the second Linux needs for a restart in which a driver hangs. With `out`
  # nobody starts the watchdog in the end.
  local boot now='' start end=420
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  on "chmod $([ -n "$2" ] && echo a-x || echo a+x) /usr/lib/raise/restart.sh"
  # What raise status says there, without a watchdog and with one: nobody has loaded its driver yet.
  on 'cd /root/still; ./raise status --json; systemctl unmask raise-watchdog.service; systemctl start raise-watchdog.service; ./raise status --json
    cat /proc/cmdline /sys/class/watchdog/watchdog0/identity; systemctl show --property RebootWatchdogUSec
    insmod /root/still/plant/hang.ko' || true # ignored: count.py reads what each of them says.
  start=$SECONDS
  # ignored: the login ends with its server, and what follows sees whether it went.
  on 'systemctl reboot' > /dev/null 2>&1 || true
  while [ $((SECONDS - start)) -lt "$end" ]; do
    sleep 2
    now=$(on cat /proc/sys/kernel/random/boot_id 2> /dev/null) || now=''
    [ -z "$now" ] || [ "$now" = "$boot" ] || break
  done
  if [ -n "$now" ] && [ "$now" != "$boot" ]; then
    echo "back after $((SECONDS - start)) s"
  else
    echo "hangs, $((SECONDS - start)) s after the word"
    # What ends it here is no part of the round.
    server console "$n" --size > "$1/restart.end"
    server crash "$n" --by nmi > /dev/null
    back "$boot"
  fi
}

stays() { # stays <folder> <seconds>: whether the system that started in the second Linux is the same one after that time
  local boot now end=$((SECONDS + $2))
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  on 'cat /proc/cmdline; ls -l /proc/vmcore; systemctl is-system-running; systemctl is-enabled kdump-tools.service; findmnt -n /keep; systemctl --failed --no-legend --plain' \
    > "$1/system.txt" 2>&1 || true # ignored: count.py reads what each of them says.
  while [ "$SECONDS" -lt "$end" ]; do
    sleep 5
    now=$(on cat /proc/sys/kernel/random/boot_id 2> /dev/null) || continue
    [ "$now" = "$boot" ] || break
  done
  echo "up for $(on cut -d. -f1 /proc/uptime) s, $([ "$now" = "$boot" ] && echo 'the same Linux' || echo 'another Linux')" >> "$1/system.txt"
  # Back to a server that started in the usual way.
  if [ "$now" = "$boot" ]; then
    restart
  fi
}

fresh() { # fresh <n> <folder>: a new server and a new folder for what it says
  n=$1 out=$2 cpus=${CPUS:-4} region=${REGION:-1} port=$((20000 + RANDOM % 10000))
  mkdir "$out"
  out=$(cd "$out" && pwd)
  work=$(mktemp -d)
  # shellcheck disable=SC2064 # this very folder
  trap "rm -r -- '$work'" EXIT
  say 'building'
  build "$work"
  say 'a new server'
  setup
}

finish() { # what ran, and the hashes of everything that is kept
  local tree
  tree=$(git -C "$repo" rev-parse 'HEAD^{tree}')
  [ -z "$(git -C "$repo" status --porcelain)" ] || tree="$tree with changes"
  { on 'uname -r; sed -n "s/^model name.*: //p" /proc/cpuinfo | head -1; [ -d /sys/firmware/efi ] && echo "firmware: UEFI" || echo "firmware: BIOS"'
    echo "tree $tree, for $keeps, $cpus processors, a kept region of $region GiB, IOMMU: ${IOMMU:-none}"; } > "$out/where.txt"
  # Two trees that were compiled into one folder gave a mix of both once, and no file said so.
  (cd "$work" && sha256sum first-* raise*) > "$out/programs.txt"
  server down "$n"
  [ "$keeps" = machines ] || server down "${CONTROL:-$((n + 1))}"
  (cd "$out" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) > "$work/sums"
  mv "$work/sums" "$out/SHA256SUMS"
}

loads() {
  local code=0
  [ $# = 2 ] || usage
  fresh "$@"
  on 'bash /root/still/loads.sh' > "$out/loads.txt" 2>&1 || code=1
  finish
  cat "$out/loads.txt"
  return "$code"
}

second() { # second: the server crashes once and is then in a second Linux, with its own system
  local boot order
  on 'bash /root/still/server.sh module; /root/still/image/next region' > /dev/null
  on "bash /root/still/server.sh image raise-first look.how 'real /dev/vda1'"
  on '/root/still/raise arm --image /root/still/second.img' > "$work/arm.txt" || { cat "$work/arm.txt" >&2; exit 2; }
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  # Beside the wait, as in a round.
  timeout 60 bash "${SERVER:-$here/../qemu/server.sh}" ssh "$n" 'bash /root/still/server.sh crash 1 -1 0' > /dev/null 2>&1 < /dev/null &
  order=$!
  back "$boot"
  kill "$order" 2> /dev/null || true # ignored: it may have ended by itself
  on 'test -e /proc/vmcore' || { echo 'the first crash did not end in a second Linux' >&2; exit 2; }
}

steps() {
  local step how where ends boot from line after planted code=0
  [ $# -ge 2 ] || usage
  # None of the kinds is played, so the server gets nothing that only one of them needs, such as a dump tool from the internet.
  kinds=()
  fresh "$1" "$2"
  # The list is not on standard input: a login would read it away.
  while read -r step how where ends <&3; do
    [[ $step != '#'* ]] && [ -n "$step" ] || continue
    [ $# = 2 ] || [[ " ${*:3} " = *" $step "* ]] || continue
    # Each step begins with a first crash. One that came back from the step before knows only the memory that the Linux
    # before it had got until then.
    if on 'test -e /proc/vmcore'; then
      restart --force
    fi
    second
    boot=$(on cat /proc/sys/kernel/random/boot_id)
    from=$(server console "$n" --size)
    # ignored: its server is gone in the end, and steps.py reads what it said before.
    timeout 60 bash "${SERVER:-$here/../qemu/server.sh}" ssh "$n" "bash /root/still/server.sh broken $how $where" > "$out/$step.txt" 2>&1 < /dev/null || true
    back "$boot"
    server console "$n" --from "$from" | tr -d '\r' > "$out/$step.console.txt"
    after=restarted
    ! on 'test -e /proc/vmcore' || after=back
    # ignored: a server that started as usual has none, and steps.py judges that.
    on "grep -F '$boot' /keep/raise/wakes.jsonl" > "$out/$step.wake.jsonl" || true
    # At its own place: a crash somewhere else says nothing about this step.
    case $how in
      program) planted="after the step $where" ;;
      kernel) planted="in ${where%:*}, call ${where#*:}" ;;
      *) planted='after all of it' ;;
    esac
    # ignored: grep fails when it counts none, and steps.py judges that.
    planted=$(grep -av 'end Kernel panic' "$out/$step.console.txt" | grep -cF "planted by a test: $planted" || true)
    line="$step: planted $planted, said before: $(sed -n 's/.*still: protected: //p' "$out/$step.console.txt" | tail -n 1), then: $after, has to be: $ends"
    echo "$line" | tee -a "$out/steps.txt"
  done 3< "$here/still/steps.txt"
  finish
  python3 -I "$here/still/steps.py" "$out" "${@:3}" || code=1
  return "$code"
}

run() {
  local rounds=${3:-4} number kind sender echo
  [ $# -ge 2 ] || usage
  [ $# -le 3 ] || kinds=("${@:4}")
  [ -n "${UEFI:-}" ] || [[ " ${kinds[*]} " != *' CONTROL-zeros '* ]] || { echo 'CONTROL-zeros needs UEFI' >&2; exit 2; }
  fresh "$1" "$2"
  python3 -I "$here/still/send.py" "$port" &
  sender=$!
  python3 -I "$here/still/busy.py" echo "$port" &
  echo=$!
  # shellcheck disable=SC2064 # this very folder and these very processes
  trap "rm -r -- '$work'; kill $sender $echo" EXIT
  for number in $(seq "$rounds"); do
    for kind in "${kinds[@]}"; do round "$kind" "$number"; done
  done
  finish
  check "$out"
}

check() {
  (cd "$1" && sha256sum --check --quiet SHA256SUMS) || { echo "INCOMPLETE $1: a file was changed"; exit 2; }
  python3 -I "$here/still/count.py" "$1"/*-*/
}

case ${1:-} in
  run) shift; run "$@" ;;
  loads) shift; loads "$@" ;;
  steps) shift; steps "$@" ;;
  check) [ $# = 2 ] || usage; check "$2" ;;
  *) usage ;;
esac
