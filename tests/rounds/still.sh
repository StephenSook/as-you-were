#!/usr/bin/env bash
# Does the second Linux go on only when nobody else can write any more? A server crashes for real, again and again, and
# in some rounds one of its processors is made deaf to the stop signal first. Then no machine may go on, and the reason
# has to be in /keep after the restart.
#
#   still.sh run <n> <folder> [<rounds> [<kind>...]]   rounds of each kind (default 4) on server n of tests/qemu/server.sh,
#                                                      raw output into the new folder. The server's disk is thrown away.
#   still.sh check <folder>                            what the raw output shows, counted again from the files
#
# The kinds, and what has to come out:
#   whole           everything as it should be, under full load: it goes on, and no page is written by anybody else
#   less            one processor was switched off before: it goes on with the others
#   deaf            one processor never hears the stop signal: nothing goes on, the processor is named
#   late            one hears it only after 1.5 s: it goes on with nobody writing, or it does not go on
#   stranger        a card that is not on the loader's list may write: nothing goes on, the card is named
#   CONTROL-deaf    as deaf, with the check taken out of the first program: it goes on beside a processor that writes
#   CONTROL-cards   as whole, but the cards are left alone: it goes on beside a network card that writes
# A control has to go wrong. If it does not, the test cannot see what it is there for.
#
# No real machine runs in these rounds: a small program (still/look.c) stands where they would go on.
# Exit code: 0 all as it has to be, 1 it is not, 2 a round is not complete.
# HOST_MODULE names a kernel module that is built already; without it zig has to be on the PATH.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../.." && pwd)
kinds=(whole less deaf late stranger CONTROL-deaf CONTROL-cards)
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/still.sh" >&2; exit 2; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" >&2; }

build() { # build <folder>: everything the server gets, made from this tree
  local to=$1 cargo=${CARGO:-cargo} release control first
  mkdir -p "$to/plant" "$to/image" "$to/install"
  cp "$here"/still/* "$to/plant/"
  make -C "$to/plant" > "$to/plant.txt" 2>&1 || { tail -5 "$to/plant.txt" >&2; exit 2; }
  "${CC:-cc}" -O2 -Wall -Wextra -Werror -static -o "$to/image/next" "$to/plant/look.c"
  cp "$repo"/raise/install/* "$to/install/"

  if [ -n "${HOST_MODULE:-}" ]; then
    cp "$HOST_MODULE" "$to/virtax_host.ko"
  else
    cp -R "$repo/virtax/worker/kernel" "$to/kernel"
    # shellcheck disable=SC2046 # the file is a list of words
    (cd "$to/kernel" && zig $(grep -v '^#' zig-as-c) -femit-bin=host.c zig/host.zig && make) > "$to/module.txt" 2>&1 ||
      { tail -5 "$to/module.txt" >&2; exit 2; }
    cp "$to/kernel/virtax_host.ko" "$to/"
  fi

  release=${CARGO_TARGET_DIR:-$repo/raise/target}/x86_64-unknown-linux-musl/release
  cd "$repo/raise"
  for control in go-on-anyway leave-cards; do
    "$cargo" build --release --locked --quiet -p raise-first --features "control-$control"
    cp "$release/raise-first" "$to/first-$control"
  done
  "$cargo" build --release --locked --quiet
  cp "$release/raise-first" "$release/raise" "$to/"
  cd "$OLDPWD"
  for first in raise-first first-go-on-anyway first-leave-cards; do
    bash "$repo/raise/image/build.sh" --first "$to/$first" --out "$to/$first.img" --add "$to/image" > "$to/$first.txt"
  done
}

on() { server ssh "$n" "$@"; }

back() { # back <boot id>: wait until another Linux than this one can be logged in to
  local id
  for _ in $(seq 240); do
    id=$(on cat /proc/sys/kernel/random/boot_id 2> /dev/null || true)
    [ -z "$id" ] || [ "$id" = "$1" ] || return 0
    sleep 0.5
  done
  echo 'the server did not come back' >&2
  exit 2
}

setup() { # a new server with our areas in force, the test's files in /root/still and virtax's own services switched off
  local more boot
  truncate -s 1G "$work/drive.img"
  # A network card whose driver is not in the second Linux, a drive, and a card that nothing knows (edu).
  more="-netdev user,id=side,net=192.168.76.0/24,hostfwd=udp:127.0.0.1:$port-192.168.76.15:9 -device e1000e,netdev=side"
  more+=" -drive file=$work/drive.img,if=none,id=drive,format=raw -device nvme,serial=1,drive=drive -device edu"
  server down "$n"
  server up "$n" --fresh --virtax release --mem 5120 --cpus "$cpus" --qemu "$more"
  cp "$here/still/server.sh" "$work/server.sh"
  tar -C "$work" -c install server.sh virtax_host.ko plant/plant.ko raise raise-first.img first-go-on-anyway.img \
    first-leave-cards.img | on 'mkdir -p /root/still && tar -x -C /root/still'
  on 'bash /root/still/install/install.sh --region 1 --keep 1 --second 512' > "$out/install.txt"
  # What this test loads has to be the only thing that uses the module and the kept memory.
  on 'bash /root/still/server.sh alone'
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  on 'systemctl reboot' || true
  back "$boot"
  on 'findmnt -n /keep' > /dev/null || { echo '/keep is not mounted after the installation' >&2; exit 2; }
}

round() { # round <kind> <number>
  local kind=$1 number=$2 to=$out/$1-$2 crash=$(($2 % cpus)) deaf=-1 late=0 first=raise-first boot from running flood
  mkdir "$to"
  case $kind in
    deaf | late | CONTROL-deaf) deaf=$(((crash + 1 + number % (cpus - 1)) % cpus)) ;;
  esac
  case $kind in
    late) late=1500 ;;
    CONTROL-deaf) first='first-go-on-anyway' ;;
    CONTROL-cards) first='first-leave-cards' ;;
    less) crash=0; on "echo 0 > /sys/devices/system/cpu/cpu$((1 + number % (cpus - 1)))/online" ;;
  esac
  on "bash /root/still/server.sh module && bash /root/still/server.sh image $first"
  on '/root/still/raise arm --image /root/still/second.img' > "$to/arm.txt"
  # Another card may write from now on, and the loader has not seen it.
  [ "$kind" != stranger ] || on 'bash /root/still/server.sh stranger'
  # Full load on the drives and on the main network card, and a few packets a second to the other one.
  on 'bash /root/still/server.sh load'
  server ssh "$n" 'cat > /dev/null' < /dev/zero > /dev/null 2>&1 &
  flood=$!
  sleep 2
  running=$(on nproc)
  boot=$(on cat /proc/sys/kernel/random/boot_id)
  from=$(server console "$n" --size)
  # The login never ends in order: its server is gone.
  timeout 5 bash "${SERVER:-$here/../qemu/server.sh}" ssh "$n" "bash /root/still/server.sh crash $crash $deaf $late" \
    > /dev/null 2>&1 < /dev/null || true
  back "$boot"
  kill "$flood" 2> /dev/null || true
  # Addresses and hashes of public certificates look like secrets to a scanner. Apart from that it is kept as it came.
  server console "$n" --from "$from" | tr -d '\r' |
    sed -E "s/([0-9]{1,3}\.){3}[0-9]{1,3}/(address)/g; s/(X\.509 cert '.*: )[0-9a-f]{40}'/\1(hash)'/" > "$to/console.txt"
  on "grep -F '$boot' /keep/raise/wakes.jsonl" > "$to/wake.jsonl" || true
  printf '{"kind":"%s","processors":%s,"crash":%s,"deaf":%s,"boot":"%s","utc":"%s"}\n' \
    "$kind" "$running" "$crash" "$deaf" "$boot" "$(date -u +%FT%TZ)" > "$to/round.json"
  python3 -I "$here/still/count.py" "$to" || true
}

run() {
  local rounds number kind tree sender
  [ $# -ge 2 ] || usage
  n=$1 out=$2 rounds=${3:-4} cpus=4 port=$((20000 + RANDOM % 10000))
  shift 2
  [ $# -eq 0 ] || shift
  [ $# -eq 0 ] || kinds=("$@")
  mkdir "$out"
  out=$(cd "$out" && pwd)
  work=$(mktemp -d)
  # shellcheck disable=SC2064 # this very folder
  trap "rm -r -- '$work'" EXIT
  say 'building'
  build "$work"
  say 'a new server'
  setup
  python3 -I "$here/still/send.py" "$port" &
  sender=$!
  # shellcheck disable=SC2064 # this very folder and this very process
  trap "rm -r -- '$work'; kill $sender" EXIT
  for number in $(seq "$rounds"); do
    for kind in "${kinds[@]}"; do round "$kind" "$number"; done
  done
  tree=$(git -C "$repo" rev-parse 'HEAD^{tree}')
  [ -z "$(git -C "$repo" status --porcelain)" ] || tree="$tree with changes"
  { on 'uname -r; sed -n "s/^model name.*: //p" /proc/cpuinfo | head -1'; echo "tree $tree"; } > "$out/where.txt"
  server down "$n"
  (cd "$out" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) > "$work/sums"
  mv "$work/sums" "$out/SHA256SUMS"
  check "$out"
}

check() {
  (cd "$1" && sha256sum --check --quiet SHA256SUMS) || { echo "INCOMPLETE $1: a file was changed"; exit 2; }
  python3 -I "$here/still/count.py" "$1"/*-*/
}

case ${1:-} in
  run) shift; run "$@" ;;
  check) [ $# = 2 ] || usage; check "$2" ;;
  *) usage ;;
esac
