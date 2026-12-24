#!/usr/bin/env bash
# A machine that is not strict has to take the same path with our monitor as with virtax's own: the same calls to the
# kernel's vhost, in the same order, while it starts and answers once.
#
#   keep-calls.sh run <n> <folder> <out>   three rounds on server n of tests/qemu/server.sh, each with a fresh server:
#                                          virtax's own v0.1.18; the monitor from <folder> (see hold.sh build) with a
#                                          machine that is not strict; and the same monitor with a strict machine.
#                                          The first two lists have to be equal. The third is the control: it has to
#                                          differ, or the comparison would see nothing.
#                                          Raw lists into the new folder <out>.
#
# The calls are read with strace from every monitor of the server; of each call only its name is compared.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }
target=${CARGO_TARGET_DIR:-$here/../../virtax/target}

round() { # round <n> <out> <name> <virtax> [strict]
  local n=$1 out=$2 name=$3 virtax=$4 strict=${5:-} over=$2/over-$3 answer at port
  mkdir -p "$over/etc/systemd/system/virtax-worker.service.d"
  if [ -n "$strict" ]; then
    printf '[Service]\nEnvironment=VIRTAX_STRICT_OWNER=1:new\nEnvironment=VIRTAX_STRICT_OWNERS=/var/lib/virtax-strict-owners\n' > "$over/etc/systemd/system/virtax-worker.service.d/10-strict.conf"
  fi
  server down "$n"
  server up "$n" --fresh --virtax "$virtax" --add strace --files "$over"
  server ssh "$n" 'cat > /root/save-cost && chmod 700 /root/save-cost' < "$target/release/save-cost"
  server ssh "$n" 'cat > /root/stand_ins.sh && chmod 700 /root/stand_ins.sh' < "$here/stand_ins.sh"
  # shellcheck disable=SC2016 # the server puts these in
  read -r at port <<< "$(server ssh "$n" 'set -e
    program=$(cat)
    /root/stand_ins.sh start 1000 # first: it waits until the worker has made its monitors
    for pid in $(pgrep -x virtax-vmm); do nohup strace -f -q -e trace=ioctl -o "/root/calls.$pid" -p "$pid" < /dev/null > /dev/null 2>&1 & done
    sleep 1
    net=$(vx network create --name calls --json | jq -r .id)
    machine=$(vx machine create "$(cat /root/python.disk)" --name calls --cpus 1 --memory 512M --net "eth0=$net" --wait --json \
      -- python -I -c "$program" | jq -r .id)
    vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r "\"\(.address) \(.port)\""' < "$here/hold_guest.py")"
  answer=$(python3 -I -c 'import socket, sys, time
for _ in range(300):
    try:
        c = socket.create_connection((sys.argv[1], int(sys.argv[2])), timeout=3)
        c.sendall(b"1\n")
        print(c.recv(16).decode().strip())
        break
    except OSError:
        time.sleep(0.2)' "$at" "$port")
  # ignored: strace and the asker may have ended by themselves; an empty trace is caught below as INCOMPLETE
  server ssh "$n" 'sleep 1; pkill -x strace || true; pkill -x save-cost || true; sleep 0.5; cat /root/calls.* | grep -o "VHOST_[A-Z_]*"' > "$out/$name.txt" || true
  echo "$name: the machine answered '$answer', $(wc -l < "$out/$name.txt") calls to vhost" | tee -a "$out/rounds.txt"
  server down "$n"
  server faults "$n" > "$out/faults-$name.txt" || [ $? = 3 ]
  [ "$answer" = 1 ]
}

run() {
  local n=$1 build=$2 out=$3 code=0 sums
  mkdir "$out"
  round "$n" "$out" virtax release
  round "$n" "$out" ours "$build"
  round "$n" "$out" strict "$build" strict
  # Each of the three traces has to hold calls: an empty one differs from everything and proves nothing.
  if [ "$(wc -l < "$out/virtax.txt")" -lt 8 ] || [ "$(wc -l < "$out/ours.txt")" -lt 8 ] || [ "$(wc -l < "$out/strict.txt")" -lt 4 ]; then
    echo 'INCOMPLETE  too few calls were seen in one of the three traces for the comparison to mean anything' | tee -a "$out/rounds.txt"; code=3
  elif ! cmp -s "$out/virtax.txt" "$out/ours.txt"; then
    echo 'NOT  our monitor calls vhost in another way than virtax for a machine that is not strict' | tee -a "$out/rounds.txt"; code=1
  elif cmp -s "$out/virtax.txt" "$out/strict.txt"; then
    echo 'NOT  the control shows no difference: a strict machine has to call vhost in another way' | tee -a "$out/rounds.txt"; code=1
  else
    echo 'same calls for a machine that is not strict, other calls for a strict one' | tee -a "$out/rounds.txt"
  fi
  sums=$(cd "$out" && find . -type f -print0 | sort -z | xargs -0 sha256sum)
  printf '%s\n' "$sums" > "$out/SHA256SUMS"
  return "$code"
}

case ${1:-}:$# in
  run:4) run "$2" "$3" "$4" ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/keep-calls.sh" >&2; exit 2 ;;
esac
