#!/usr/bin/env bash
# The usual restart (systemctl reboot) of a server whose Linux crashed before and went on in the second one, with a machine in it, on a
# virtual server with UEFI. Does it come back, and with one reset?
#
#   rounds.sh <n> <folder> <build> <rounds> <crashes>   server <n> of tests/qemu/server.sh is made anew with that build (next.sh). Then so
#                                                       many rounds: a machine, so many crashes in a row, the restart. The folder is made
#                                                       here. count.py says what came.
#
# After a crash it waits until the server calls itself protected again, up to 2 minutes. GROWS=0 is for a build without raise grow: it waits
# 40 s. OFF=1 switches raise grow off. DOWN=<APIC number>: before the last crash that processor is taken down by hand. NMI=1: before the
# restart one interrupt that cannot be held off is sent to the processor with APIC number 0, which has to sleep since a crash. HOW=b: the
# restart of an emergency (sysrq b) in the place of the usual one. HOW=crash: one more crash, with raise grow off or not there.
# SIZE is the memory of the machine (512M). FIRMWARE=bios: SeaBIOS. REGION and MEM as in next.sh. Needs root, perf and the package ovmf.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# = 5 ] || { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/rounds.sh" >&2; exit 2; }
n=$1 out=$2 build=$3 rounds=$4 crashes=$5 good=0
export QEMU=$here/qemu
server() { bash "${SERVER:-$here/../../qemu/server.sh}" "$@"; }
on() { timeout 30 bash "${SERVER:-$here/../../qemu/server.sh}" ssh "$n" "$@" < /dev/null; }
say() { echo "$(date -u +%T) $*"; }
other() { # other <boot id> <seconds>: until another Linux than this one answers
  local end=$((SECONDS + $2)) now
  while [ "$SECONDS" -lt "$end" ]; do
    now=$(timeout 8 bash "${SERVER:-$here/../../qemu/server.sh}" ssh "$n" 'cat /proc/sys/kernel/random/boot_id' < /dev/null 2> /dev/null) || now=''
    [ -z "$now" ] || [ "$now" = "$1" ] || return 0
    sleep 0.5
  done
  return 1
}
ends() { # ends <command>: the server ends in it, so the connection does too
  timeout 5 bash "${SERVER:-$here/../../qemu/server.sh}" ssh "$n" "$1" < /dev/null > /dev/null 2>&1 || true # ignored: that is what it is for
}
mkdir "$out" || exit 2
exec > >(tee "$out/log.txt") 2>&1
state=$(server show "$n" 2> /dev/null | sed -n 's|^folder=||p')
[ -d "$state" ] || { echo "server $n has no folder yet: make it once with server.sh up"; exit 2; }
# The console of a server goes on from the rounds before. Only what comes from here on belongs to this folder.
older=$(stat -c %s "$state/console.txt" 2> /dev/null || echo 0)
python3 -I "$here/look.py" "$state" "$out/look.txt" "$out/over" & look=$!
bash "$here/nmis.sh" "$state" "$out/trace.txt" "$out/over" 2> "$out/trace.err" & trace=$!
finish() {
  : > "$out/over"
  # Only for these two: the tee above ends after this script, so a wait for everything has no end.
  wait "$look" "$trace"
  tail -c +$((older + 1)) "$state/console.txt" > "$out/console.txt"
  server down "$n" --hard > /dev/null 2>&1
}
trap finish EXIT
server down "$n" --hard > /dev/null 2>&1 || true # ignored: it need not be up
bash "$here/../next.sh" ready "$n" "$build" || { echo 'NOT RUN: the server was not ready'; exit 2; }
say "firmware: $(on '[ -d /sys/firmware/efi ] && echo UEFI || echo BIOS')"
if [ "${OFF:-}" = 1 ]; then
  on 'install -d /etc/raise && echo off > /etc/raise/grow && cat /etc/raise/grow' || exit 2
fi

for round in $(seq "$rounds"); do
  # shellcheck disable=SC2016 # the server puts these in
  machine=$(on "SIZE=${SIZE:-512M}"'; set -e; net=$(vx network create --json | jq -r .id); disk=$(vx disk copy $(cat /root/python.disk) --json | jq -r .id)
    vx machine create $disk --cpus 1 --memory $SIZE --net eth0=$net --wait --json -- sleep infinity | jq -r .id' | tail -1)
  inside=$(on "vx machine exec $machine -- cat /proc/sys/kernel/random/boot_id") || { say "round $round: NOT RUN: no machine"; exit 2; }
  for crash in $(seq "$crashes"); do
    if [ -n "${DOWN:-}" ] && [ "$crash" = "$crashes" ]; then
      say "round $round: taken down: $(on "c=\$(awk -v id=$DOWN '/^processor/{p=\$3} /^apicid/ && \$3 == id {print p}' /proc/cpuinfo)
        echo 0 > /sys/devices/system/cpu/cpu\$c/online && echo \"processor \$c, APIC $DOWN; running: \$(awk '/^apicid/{printf \"%s \", \$3}' /proc/cpuinfo)\"")"
      sleep 2
    fi
    was=$(on 'cat /proc/sys/kernel/random/boot_id') of=$(on nproc)
    cpu=$(((round + crash - 1) % of))
    ends "taskset -c $cpu sh -c 'echo c > /proc/sysrq-trigger'"
    other "$was" 90 || { say "round $round, crash $crash on processor $cpu: no Linux after it"; exit 1; }
    if [ "${GROWS:-1}" = 1 ]; then
      for _ in $(seq 120); do on '/usr/lib/raise/raise loaded' > /dev/null 2>&1 && break; sleep 1; done
      on '/usr/lib/raise/raise loaded' > /dev/null 2>&1; code=$?
    else sleep 40; code='not asked'; fi
    if [ "${OFF:-}" = 1 ]; then
      grep -qF 'raise grow is switched off here' <<< "$(on '/usr/lib/raise/raise status' 2>&1)" || { say "round $round: NOT RUN: the switch does nothing"; exit 2; }
    fi
    # shellcheck disable=SC2016 # the server puts these in
    say "round $round, crash $crash on processor $cpu of $of: goes on, protected again: $code, second Linux: $(on 'test -e /proc/vmcore && echo yes || echo no'), memory $(on 'awk "/^MemTotal/{print int(\$2 / 1024)}" /proc/meminfo') MiB, running: $(on 'awk "/^apicid/{printf \"%s \", \$3}" /proc/cpuinfo')"
  done
  now=''
  for _ in $(seq 60); do now=$(on "vx machine exec $machine -- cat /proc/sys/kernel/random/boot_id" 2> /dev/null) && break; sleep 1; done
  if [ "$now" = "$inside" ]; then say "round $round: the machine is the same start"; else say "round $round: ANOTHER MACHINE OR NONE: $now"; fi
  if [ "${NMI:-}" = 1 ]; then
    say "round $round: $(on 'modprobe msr; python3 -I -c "
import os, struct
ids = [line.split()[-1] for line in open(\"/proc/cpuinfo\") if line.startswith(\"apicid\")]
msr = os.open(\"/dev/cpu/0/msr\", os.O_RDWR)
base, = struct.unpack(\"<Q\", os.pread(msr, 8, 0x1B))
if not base >> 10 & 1: print(\"NOT SENT: no x2APIC\")
elif \"0\" in ids: print(\"NOT SENT: processor 0 runs, running are\", ids)
else: os.pwrite(msr, struct.pack(\"<Q\", 0x4400), 0x830); print(\"sent to 0, running are\", ids)"' 2>&1 | tail -1)"
  fi
  was=$(on 'cat /proc/sys/kernel/random/boot_id') began=$SECONDS
  say "round $round: the word on this Linux's own line: $(on 'grep -o "no_ipi_broadcast=[^ ]*" /proc/cmdline || echo none')"
  case ${HOW:-usual} in
    usual) ends 'systemctl reboot' ;;
    crash) ends "taskset -c 1 sh -c 'echo c > /proc/sysrq-trigger'" ;;
    b) ends 'sync; echo b > /proc/sysrq-trigger' ;;
  esac
  other "$was" 240 || { say "round $round: NOT BACK in 240 s"; exit 1; }
  say "round $round: restarted, back after $((SECONDS - began)) s, second Linux: $(on 'test -e /proc/vmcore && echo yes || echo no'), the word there: $(on 'grep -o "no_ipi_broadcast=[^ ]*" /proc/cmdline || echo none')"
  good=$((good + 1))
  server wait "$n" > /dev/null 2>&1 || say "round $round: virtax is not ready after the restart"
  for _ in $(seq 90); do on '/usr/lib/raise/raise loaded' > /dev/null 2>&1 && break; sleep 1; done
  on '/usr/lib/raise/raise status' 2>&1 | head -2
  on "vx machine stop $machine --force --wait; vx machine remove $machine --disks all" > /dev/null 2>&1 || say "round $round: the machine could not be taken away"
done
say "back from $good of $rounds restarts. How, says: python3 tests/rounds/uefi/count.py <this folder>"
