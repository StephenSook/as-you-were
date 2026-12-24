#!/usr/bin/env bash
# Does a caller outside get a reset when nothing answers for a machine whose public port is on ANOTHER server than
# the machine? Runs against a cluster of tests/qemu/cluster.sh that is already up: server 60 is the ingress, 61 and
# 62 are workers, and 63 is the helper that has vx and the guest's disk. About 10 minutes. It makes one machine per
# case, on worker-2 (server 61), and takes them away again.
#
#   silence-cluster.sh run <out>     AYW_STATE and AYW_NET as for cluster.sh. Raw lines into the new folder <out>.
#                                    SERVER_SH=<path> to use another server.sh than the one beside this script.
#                                    ASKER=<path> to the built asker (tests/strict/save-cost), default from
#                                    CARGO_TARGET_DIR.
#
# Cases, in this order: the monitor frozen and let go on; the monitor killed; the machine stopped by virtax with
# --force; and LAST the machine's server switched off (server.sh down --hard): after it the cluster is not whole.
# For each: silence, a reset or an answer on a connection made before and on a new one, at once and 20 s later, and
# each reset that came from the public port with the hardware address of the computer that sent it (tcpdump here).
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server_sh=${SERVER_SH:-$here/../qemu/server.sh}
server() { bash "$server_sh" "$@"; }
asker=${ASKER:-${CARGO_TARGET_DIR:-$here/../../virtax/target}/release/save-cost}
export AYW_NET=${AYW_NET:-160}
bridge=ayw$AYW_NET

run() {
  local out=$1 case machine port address worker n disk net sums watcher own seen code=0
  [ -x "$asker" ] || { echo "the asker is not built: $asker" >&2; exit 2; }
  mkdir "$out"
  # shellcheck disable=SC2016 # the server puts these in
  disk=$(server ssh 63 'cat /root/python.disk 2> /dev/null || vx disk list --json | jq -r "[.disks[] | select(.name == \"python\")][0].id // empty"')
  [ -n "$disk" ] || { echo 'the cluster has no disk named python (vx disk from-image <the guest image> --name python)' >&2; exit 2; }
  net=$(server ssh 63 'vx network create --name silence --json | jq -r .id')
  # shellcheck disable=SC2016
  for n in 60 61 62; do
    echo "$n $(server show "$n" | sed -n 's/^address=//p') $(server ssh "$n" 'cat /sys/class/net/$(ip -o route get 1.1.1.1 | sed -n "s/.* dev \([^ ]*\).*/\1/p")/address')"
  done > "$out/servers.txt"
  for case in stopped killed ended off; do
    # Each machine has a copy of the disk for itself: the machine before can still be on its way out.
    own=$(server ssh 63 "vx disk copy $disk --name silence-$case --json 2> /dev/null | jq -r '.id // empty'" || true) # ignored: without a copy the round goes on with the disk itself, and says so in rounds.txt
    if [ -n "$own" ]; then echo "$case: its own copy of the disk"; else echo "$case: the disk itself, no copy could be made"; fi >> "$out/rounds.txt"
    read -r machine address port worker <<< "$(server ssh 63 "set -e
      program=\$(cat)
      machine=\$(vx machine create ${own:-$disk} --name silence-$case --cpus 1 --memory 512M --net eth0=$net --on worker-2 --wait --json -- python -I -c \"\$program\" | jq -r .id)
      vx port allocate ports tcp --to \"\$machine:eth0:8080\" --json | jq -r \"\\\"\$machine \\(.address) \\(.port)\\\"\" | tr '\n' ' '
      vx machine get \"\$machine\" --json | jq -r .on" < "$here/hold_guest.py")"
    case $worker in worker-2) n=61 ;; worker-3) n=62 ;; *) echo "the machine is on $worker, which is no worker of this cluster" >&2; exit 2 ;; esac
    echo "$case: machine on $worker (server $n), public port at the ingress" | tee -a "$out/rounds.txt"
    server ssh "$n" 'cat > /root/save-cost && chmod 700 /root/save-cost' < "$asker"
    # Every packet of the public port is taken down. The caller's own packets are the control: a capture that
    # holds none of them saw nothing, and then its "no reset" says nothing.
    tcpdump -e -n -l -i "$bridge" "tcp port $port" > "$out/wire-$case.txt" 2> "$out/wire-$case.err" &
    watcher=$!
    SILENCE_OFF="bash '$server_sh' down $n --hard" python3 -I "$here/silence.py" "$address" "$port" "$machine" "$out/seen.jsonl" "$case" \
      -- bash "$server_sh" ssh "$n" -- bash "$server_sh" ssh 63 | tee -a "$out/steps.txt" || code=3
    sleep 1
    kill "$watcher" 2> /dev/null || true # ignored: the capture may have ended by itself
    wait "$watcher" 2> /dev/null || true # ignored: its end is not a result; what it wrote is counted below
    # Resets that come FROM the public port: those the caller's own computer sends when it gives up are left out.
    grep "\.$port > [0-9.]*: Flags \[R" "$out/wire-$case.txt" > "$out/resets-$case.txt" || true # ignored: grep ends with 1 when it finds none
    seen=$(grep -c "> [0-9.]*\.$port: " "$out/wire-$case.txt" || true) # ignored: as the line before
    echo "$case: $(grep -c . "$out/resets-$case.txt" || true) resets came from the public port; the capture saw $seen packets of the caller to it" | tee -a "$out/rounds.txt" # ignored: as above
    if [ "$seen" = 0 ]; then
      echo "INCOMPLETE  $case: the capture saw no packet to the public port at all, so it could not have seen a reset" | tee -a "$out/rounds.txt"
      code=3
    fi
    server ssh 63 "vx machine stop $machine --force > /dev/null 2>&1
      for i in \$(seq 1 30); do vx machine remove $machine ${own:+--disks all} > /dev/null 2>&1 && break; sleep 3; done
      # ignored: taking the machine away is tried 30 times; what is left is written into this file
      vx machine list 2>&1 | tail -4" > "$out/machines-after-$case.txt" || true
    [ "$case" = off ] || server ssh "$n" 'rm -f /root/save-cost' || true # ignored: the server that was switched off cannot be reached
  done
  server ssh 63 "vx network remove $net > /dev/null 2>&1" || true # ignored: a network that a machine still holds stays, and the machines' file says which
  { date -u +%FT%TZ; echo "load of the computer under the servers: $(cut -d' ' -f1-3 /proc/loadavg)"; } > "$out/server.txt"
  python3 -I "$here/silence.py" facts "$out" "${COMMIT:-$(git -C "$here" rev-parse HEAD)}" "bash tests/strict/silence-cluster.sh run <out>"
  sums=$(cd "$out" && find . -type f -print0 | sort -z | xargs -0 sha256sum)
  printf '%s\n' "$sums" > "$out/SHA256SUMS"
  echo "the server that was switched off stays off: server $n"
  return "$code"
}

case ${1:-}:$# in
  run:2) run "$2" ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/silence-cluster.sh" >&2; exit 2 ;;
esac
