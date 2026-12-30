#!/usr/bin/env bash
# A test server on which a machine made with vx goes on when its Linux crashes. This only makes it ready: virtax is
# installed by its own installer from a release with our build in it, and the kept areas and the second Linux are in
# force. What becomes of a machine there is for tests/rounds/run.py to say. What it needs for a round that counts stands in
# README.md beside this, under "Before a series".
#
#   next.sh ready <n> <build>   server n of tests/qemu/server.sh, new, with this build: what tests/qemu/release.sh packs,
#                               unpacked. Or virtax-vmm, virtax-worker and the module's package alone; then our own
#                               programs come from the folder TOOLS, or are built here.
#   next.sh placed <n>          before each round: starts server n again until its Linux has found as much room for the
#                               second one as was asked for, waits until that one is loaded, and says how many starts had
#                               not that much
#   next.sh play <run> -- <command>
#                               one round: the command that calls run.py with that name for --run. When it ends with 75 and
#                               says NOT STARTED or NOT A RESULT, the computer under the server had no memory left. That is
#                               written into the list of the orders. An order to crash our build counts all the same. The
#                               round is not played again by itself: it needs a new order with another name.
#   next.sh more <n> <build>    server n, which runs with this build already, as each server of a cluster does. One
#                               without a worker keeps only the connections of callers, and has no region.
#   next.sh left <n> <folder>   one crash of server n, which is ready: what whoever has a connection to a machine is told
#                               when it cannot come back, or what is kept of it is damaged. Raw output into the new folder.
#
# REGION is the size of the kept region for machines in GiB (1), MACHINES how many the server may have at most. SECOND is
# what is set aside for the second Linux in MiB: without it as much as raise/install/install.sh asks for by itself. MEM is
# all memory of the server in MiB, for one that is to be larger than these need. A computer on which several tests run can
# say in /etc/ayw-largest how large one may be: the MiB, and the slice of systemd for which that does not count, because
# one test alone has it. A larger one is not started. LINUX is a folder with the packages of another kernel of Ubuntu 24.04
# (image, modules and headers), which the server gets before our part is installed on it.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../.." && pwd)
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/next.sh" >&2; exit 2; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" >&2; }
on() { server ssh "$n" "$@"; }

tools() { # tools <build> <folder>: the programs that the server gets, and which of them were made together
  local part made name
  for name in "$1"/virtax-*; do
    [[ $name == *.service ]] || [ ! -f "$name" ] || cp "$name" "$2/"
  done
  if [ -d "$1/raise/bin" ]; then
    cp "$1"/raise/bin/* "$2/"
  elif [ -n "${TOOLS:-}" ]; then
    cp "$TOOLS"/{raise-first,raise,raise-state,raise-net,raise-next} "$2/"
  else
    for part in . net next; do
      made=$(cd "$repo/raise/$part" && cargo build --release --locked --quiet --bins --message-format=json |
        python3 -I -c 'import json, sys
for said in map(json.loads, sys.stdin):
    if said.get("executable"):
        print(said["executable"])')
      # shellcheck disable=SC2086 # one path in each line
      cp $made "$2/"
    done
  fi
  # One that is packed has its list already, and the installer holds the programs against it.
  [ -f "$2/release" ] || bash "$repo/raise/install/list.sh" "$2" >&2
}

restarted() { # restarted <boot id>: wait until another Linux than this one can be logged in to
  local id
  local end=$((SECONDS + 1200))
  while [ "$SECONDS" -lt "$end" ]; do
    id=$(on cat /proc/sys/kernel/random/boot_id 2> /dev/null || true) # ignored: no answer is asked again, up to the end of the loop
    [ -z "$id" ] || [ "$id" = "$1" ] || return 0
    sleep 0.5
  done
  echo 'the server did not come back' >&2
  exit 2
}

room() { # what this Linux has set aside for the second one. While that is being loaded, the kernel says that this is busy
  # shellcheck disable=SC2016 # this shell is on the server
  on 'for _ in $(seq 60); do cat /sys/kernel/kexec_crash_size 2> /dev/null && exit; sleep 1; done; cat /sys/kernel/kexec_crash_size'
}

# Linux puts itself at a random place at each start, and then no free piece may be left that is large enough. Such a
# server is not protected and says so. That is no round, but how often it was so is part of the result.
placed() {
  local boot size asked none=0
  # In MiB. When the first of two parts finds its place where Linux needs no second one, the room is less than that.
  asked=$(on cat /proc/cmdline | tr ' ' '\n' | awk -F '[=M]' '$1 == "crashkernel" { all += $2 } END { print all + 0 }')
  [ "$asked" -gt 0 ] || { echo 'this server asks for no room for the second Linux' >&2; exit 2; }
  size=$(room)
  while [ $((size >> 20)) -lt "$asked" ]; do
    none=$((none + 1))
    [ "$none" -lt 10 ] || { echo 'ten starts, and none had room enough for the second Linux' >&2; exit 2; }
    boot=$(on cat /proc/sys/kernel/random/boot_id)
    on 'systemctl reboot' || true # ignored: the connection ends with the server, and the next line looks whether it came back
    restarted "$boot"
    server wait "$n" >&2
    size=$(room)
  done
  echo "starts without room for the second Linux: $none"
}

# A server that has just started has no second Linux yet: its unit loads one when virtax has opened its network. Up to 38 s
# after the start were seen. A crash before that hits a server that is not protected.
loaded() {
  # shellcheck disable=SC2016 # the server puts these in
  on 'for _ in $(seq 180); do /root/raise/programs/raise loaded > /dev/null && break; sleep 1; done; /root/raise/programs/raise loaded' >&2
}

# The restart after the installer. Where GRUB cannot write, as on a RAID, it cannot note that it tries a start, and a usual
# restart is with the words from before, without kept memory. There the installer asks for start.sh, which starts the next
# Linux without GRUB. GRUB gets our words when that start is a good one, so no other restart may come before.
first_start() {
  local boot state code=0
  state=$(on 'grub-editenv - list' | sed -n 's/^raise_state=//p')
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  # A rented one that hangs as it goes down starts by itself. The watchdog runs until the wait below stops it.
  [ "${AYW_RIG:-qemu}" = qemu ] || on 'python3 -I - restart 900' < "$here/../metal/watchdog.py" >&2
  if [ "$state" != start ]; then
    on 'systemctl reboot' || true # ignored: the connection ends with the server, and the next line looks whether it came back
    restarted "$boot"
    server wait "$n"
    return
  fi
  say "GRUB cannot write on server $n, so the first start is made by start.sh"
  on /usr/lib/raise/start.sh >&2 || code=$?
  # 255 is a connection that ended with the Linux at its other end. Any other one is the word of start.sh.
  if [ "$code" != 0 ] && [ "$code" != 255 ]; then
    server wait "$n"
    echo "start.sh ended with $code, and server $n was not started again" >&2
    exit 2
  fi
  restarted "$boot"
  server wait "$n"
  # shellcheck disable=SC2016 # the server puts these in
  on 'for _ in $(seq 180); do [ "$(grub-editenv - list | sed -n "s/^raise_state=//p")" != ok ] || exit 0; sleep 1; done
    journalctl -b -u raise-came-up.service --no-pager -o cat; /usr/lib/raise/came-up.sh check; exit 1' >&2 ||
    { echo "the first start of server $n with kept memory is not a good one" >&2; exit 2; }
}

prepare() { # prepare <build>
  local keeps sizes region=${REGION:-1} itself=''
  work=$(mktemp -d)
  # shellcheck disable=SC2064 # this very folder
  trap "rm -r -- '$work'" EXIT
  mkdir "$work/programs"
  tools "$1" "$work/programs"
  # A build brings the scripts that were made with its programs. Those in here may be newer. A build without a list of its
  # programs is one of before 24 December 2026, and its installer misses a file: it gets those in here.
  if [ -f "$1/raise/bin/release" ]; then
    mkdir "$work/tree"
    cp -R "$1/raise" "$work/tree/"
    rm -r -- "$work/tree/raise/bin"
  else
    mkdir -p "$work/tree/raise/net" "$work/tree/virtax/worker/storage/systemd"
    cp -R "$repo/raise/install" "$repo/raise/image" "$work/tree/raise/"
    cp "$repo/virtax/worker/storage/systemd/keep.conf" "$work/tree/virtax/worker/storage/systemd/"
    cp "$repo/raise/net/image.sh" "$repo/raise/net/raise-net.service" "$work/tree/raise/net/"
  fi
  # A build with this script makes the second Linux ready itself, at every start. Nothing here helps it: or a round would say
  # nothing about a server on which somebody has only called the installer.
  [ ! -f "$1/raise/install/arm.sh" ] || itself=1
  cp "$here/next/server.sh" "$work/"
  tar -C "$work" -c . | on 'mkdir -p /root/raise && tar -x --no-same-owner -C /root/raise'
  keeps=$(on 'bash /root/raise/tree/raise/install/role.sh')
  sizes='--keep 1'
  [ "$keeps" = connections ] || sizes+=" --region $region ${MACHINES:+--machines $MACHINES}"
  on "bash /root/raise/tree/raise/install/install.sh $sizes ${SECOND:+--second $SECOND} --programs /root/raise/programs" >&2
  [ -n "$itself" ] || on 'bash /root/raise/server.sh settings'
  first_start
  placed
  if [ -n "$itself" ]; then
    say 'the server gets its second Linux ready by itself'
    loaded
    on '/usr/lib/raise/raise status' >&2
  else
    on 'bash /root/raise/server.sh image'
  fi
  say "server $n is ready and keeps $keeps"
}

allowed() { # allowed <MiB>
  local most slice file=${AYW_LARGEST:-/etc/ayw-largest}
  [ -f "$file" ] || return 0
  read -r most slice < "$file"
  [ "$1" -le "$most" ] || grep -q "/$slice/" /proc/self/cgroup || {
    echo "a server of $1 MiB is not started: outside $slice it is at most $most MiB here, and MEM sets it" >&2
    exit 2
  }
}

ready() {
  local size=${MEM:-$((3328 + ${REGION:-1} * 1024 + 2 * ${SECOND:-2048}))}
  n=$1
  say "a new server of $size MiB"
  allowed "$size"
  # Linux puts itself somewhere else at each start. The second one needs a place in one piece, so there is room for it
  # on either side of the first, above the 2 GiB below 4 GiB and beside both kept areas.
  server up "$n" --fresh --virtax "$2" --mem "$size" --cpus 4
  [ -z "${LINUX:-}" ] || another
  prepare "$2"
}

another() { # virtax makes its module for each kernel that a server gets, by DKMS
  local boot release words
  # The words of a test server on its kernel line. A lost one is seen only when a round is refused for it.
  # ignored: without the word grep finds nothing, and then there is none after the new kernel either
  words=$(on "grep -ow nousershstk /proc/cmdline || true")
  tar -C "$LINUX" -c . -C "$here" another.sh | on 'mkdir /root/linux && tar -x --no-same-owner -C /root/linux'
  release=$(on 'bash /root/linux/another.sh /root/linux')
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  on 'systemctl reboot' || true # ignored: the connection ends with the server, and the next line looks whether it came back
  restarted "$boot"
  server wait "$n"
  [ "$(on uname -r)" = "$release" ] || { echo "the server runs $(on uname -r), and not $release" >&2; exit 2; }
  # ignored: an empty answer is compared like any other
  [ "$(on "grep -ow nousershstk /proc/cmdline || true")" = "$words" ] || { echo "with $release the server has lost the word $words on its kernel line" >&2; exit 2; }
  say "the server runs $release, with virtax's module: $(on "dkms status | grep -F '$release'")"
}

# A machine that does not come back leaves connections behind. Whoever has one waits for ever when nothing answers for it.
left() { # left <n> <folder>
  local out=$2 at hears before name machines
  n=$1
  mkdir "$out"
  # shellcheck disable=SC2016 # the server's own word for it
  at=$(on 'echo "$SSH_CONNECTION"' | cut -d ' ' -f 1) # our address, as the server sees it
  python3 -I "$here/next/far.py" "$at" 7700 "$out/far.jsonl" &
  hears=$!
  # shellcheck disable=SC2064 # this very process
  trap "kill $hears 2> /dev/null || true" EXIT # ignored: it has ended before, when the round went well
  say 'three machines'
  on 'cat > /root/reach.py' < "$here/next/reach.py"
  machines=$(on "bash -s machines $at 7700" < "$here/next/left.sh")
  echo "$machines" | tee "$out/machines.txt" >&2
  for name in stays wide wide-{2..9} broken; do
    for _ in $(seq 60); do ! grep -q "\"$name\", \"began\"" "$out/far.jsonl" || break; sleep 0.5; done
    grep -q "\"$name\", \"began\"" "$out/far.jsonl" || { echo "$name has no connection to the outside" >&2; exit 2; }
  done
  before=$(on cat /proc/sys/kernel/random/boot_id)
  say 'a planted fault: one byte of what is kept of the machine "broken" is written over; then a planted crash'
  on "bash -s damage $(sed -n 's/^broken //p' <<< "$machines")" < "$here/next/left.sh" | tee "$out/before.txt" >&2
  server crash "$n" | tee "$out/crash.txt" >&2
  restarted "$before"
  # Longer than a machine may take to come back, so that whoever is told nothing by now is told nothing.
  sleep 45
  kill "$hears"
  wait "$hears" || true # ignored: it ends by the signal, and its file says what it heard
  on 'cat /run/raise/steps.txt' | tee "$out/steps.txt" >&2
  on 'cat /run/raise/net.txt' > "$out/net.txt"
  python3 -I "$here/next/left.py" "$out"
}

play() {
  local run=$1 orders=${AYW_ORDERS:-results/orders.jsonl} code=0 began said
  shift 2
  # again.py takes no list in which another name stands.
  [[ $run =~ ^[a-z0-9][a-z0-9-]{0,39}$ ]] || { printf '%q is no name of a run\n' "$run" >&2; exit 2; }
  if [ -f "$orders" ] && grep -qF "\"run\": \"$run\"" "$orders"; then
    echo "$run was ordered already. Give the new round another name" >&2
    exit 2
  fi
  began=$(date -u +%FT%T+00:00)
  said=$(mktemp)
  "$@" 2>&1 | tee "$said" || code=${PIPESTATUS[0]}
  # ignored: it has said why the round stays in the number
  [ "$code" != 75 ] || python3 "$here/again.py" --ended "$orders" "$run" "$said" "$began" "results/$run" || true
  rm -- "$said"
  exit "$code"
}

case ${1:-} in
  ready) [ $# = 3 ] && [ -d "$3" ] || usage; ready "$2" "$3" ;;
  placed) [ $# = 2 ] || usage; n=$2; placed; loaded ;;
  left) [ $# = 3 ] && [ ! -e "$3" ] || usage; left "$2" "$3" ;;
  play) [ $# -ge 4 ] && [ "$3" = -- ] || usage; shift; play "$@" ;;
  more) [ $# = 3 ] && [ -d "$3" ] || usage; n=$2; prepare "$3" ;;
  *) usage ;;
esac
