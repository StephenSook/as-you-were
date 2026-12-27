#!/usr/bin/env bash
# One minute of a strict machine whose only openings are saves: does every answer come back?
#
#   minute.sh run <n> <folder> <out> [seconds]
#       server n of tests/qemu/server.sh with the monitor from <folder> (hold.sh build). A stand-in for a saver takes
#       one instant a second (Still, GoOn, then an opening up to what the state of that instant holds), for a minute
#       unless told, and five seconds more. Meanwhile ten echoes a second are sent to the machine over UDP, each with
#       its number. Every echo has to come back, once and in its order; at the end no frame waits behind the gate and
#       none is counted lost. Raw lines into the new folder <out>: each echo with when it was sent and when it came
#       back (echoes.jsonl), each save and the moment its line was written on the server (saves.jsonl, saves-at.txt),
#       and four times a second, read and kept inside the machine and fetched at the end, the byte limit of its
#       card's send queues and what is under way in them (queue-look.txt). The last three are looks for the record and no steps.
#       This is the round for a fault in what a save, a pause or an instant does to the gate: where openings come
#       only from saves, such a fault lets no answer out at all, and a round that opens the gate by itself hides it.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }
# shellcheck source=tests/strict/which_monitor.sh
. "$here/which_monitor.sh"
target=${CARGO_TARGET_DIR:-$here/../../virtax/target}

run() {
  local n=$1 build=$2 out=$3 seconds=${4:-60} address udp over sums code=0
  mkdir "$out"
  which_monitor "$build/virtax-vmm" "$out"
  over=$out/over
  mkdir -p "$over/etc/systemd/system/virtax-worker.service.d"
  printf '[Service]\nEnvironment=VIRTAX_STRICT_OWNER=1\n' > "$over/etc/systemd/system/virtax-worker.service.d/10-strict.conf"
  server down "$n"
  server up "$n" --fresh --virtax "$build" --files "$over"
  address=$(server show "$n" | sed -n 's/^address=//p')
  server ssh "$n" 'cat > /root/save-cost && chmod 700 /root/save-cost' < "$target/release/save-cost"
  # shellcheck disable=SC2016
  read -r _ udp <<< "$(server ssh "$n" 'set -e
    program=$(cat)
    net=$(vx network create --name minute --json | jq -r .id)
    machine=$(vx machine create "$(cat /root/python.disk)" --name minute --cpus 1 --memory 512M --net "eth0=$net" --wait --json \
      -- python -I -c "$program" | jq -r .id)
    udp=$(vx port allocate ports udp --to "$machine:eth0:8081" --json | jq -r .port)
    echo "$machine $udp"' < "$here/hold_guest.py")"
  [ -n "$udp" ] || { echo 'the machine or its port is not there' >&2; exit 2; }
  # A stand-in for a saver that opens each monitor's gate to wherever frames wait, until the minute begins. It is
  # started when the machine is there: the worker makes monitors as it needs them, and one that was made after
  # the stand-ins would have none, so that its machine answered nothing for a reason that is not the monitor's.
  # shellcheck disable=SC2016 # the server puts these in
  server ssh "$n" 'cd /root; for s in /run/virtax/vmm/*.sock; do nohup ./save-cost pump "$s" 1 1000 < /dev/null > /dev/null 2>&1 & echo $! >> pumps.pid; done; sleep 0.3'
  # One instant a second, and beside each line of the stand-in the moment at which it was written.
  server ssh "$n" 'cat > /root/saver.sh && chmod 700 /root/saver.sh' << 'ON'
#!/bin/bash
# saver.sh <monitor> <region> <size> <saves>
cd /root || exit 2
./save-cost still "$1" 1 "$2" "$3" "$4" 1000000 2> saves.err | while IFS= read -r line; do
  printf '%s\n' "$line" >> saves.jsonl
  printf '%s\n' "$EPOCHREALTIME" >> saves-at.txt
done
ON
  # The machine answers while the gate is opened again and again; then only the saves open it.
  python3 -I -c 'import socket, sys
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(3)
for _ in range(20):
    try:
        s.sendto(b"warm", (sys.argv[1], int(sys.argv[2]))); s.recvfrom(64)
        # From here the machine keeps a line four times a second on its send queue; they are fetched at the end.
        s.sendto(b"queues on", (sys.argv[1], int(sys.argv[2]))); s.recvfrom(64); sys.exit(0)
    except OSError:
        pass
sys.exit(1)' "$address" "$udp" || {
    # A machine that answers nothing although the gate is opened for it again and again: that is a result.
    echo 'NOT  the machine answers before the minute begins, while the gate is opened again and again' | tee "$out/steps.txt"
    server down "$n"
    sums=$(cd "$out" && find . -type f -print0 | sort -z | xargs -0 sha256sum)
    printf '%s\n' "$sums" > "$out/SHA256SUMS"
    return 1
  }
  # shellcheck disable=SC2016
  server ssh "$n" 'cd /root
    while read -r pid; do kill "$pid" 2> /dev/null; done < pumps.pid
    sleep 0.5
    monitor=$(./save-cost busy /run/virtax/vmm/*.sock | cut -d" " -f1)
    read -r region size <<< "$(./save-cost regions | awk "\$3 == \"mapped=true\" { print \$1, \$2 }" | sed -n 1p)"
    echo "$monitor" > monitor; echo "$region $size" > region
    : > saves.jsonl
    nohup ./saver.sh "$monitor" "$region" "$size" '"$((seconds + 5))"' < /dev/null > /dev/null 2>&1 &
    echo $! > saver.pid'
  python3 -I -c 'import json, socket, sys, threading, time
address, port, seconds, raw = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(0.5)
sent, back, stop = {}, [], threading.Event()
def hear():
    while not stop.is_set():
        try:
            data = s.recvfrom(64)[0]
        except OSError:
            continue
        back.append((data.decode("ascii", "replace"), time.monotonic()))
threading.Thread(target=hear, daemon=True).start()
begun = time.monotonic()
for number in range(seconds * 10):
    text = "m%06d" % number
    sent[text] = time.monotonic()
    s.sendto(text.encode(), (address, port))
    time.sleep(max(0.0, begun + (number + 1) * 0.1 - time.monotonic()))
end = time.monotonic() + 8
while time.monotonic() < end and len(back) < len(sent):
    time.sleep(0.1)
stop.set()
came = {}
for text, when in back:
    came.setdefault(text, when)
with open(raw, "w", encoding="utf-8", newline="\n") as f:
    for text, when in sorted(sent.items()):
        f.write(json.dumps({"echo": int(text[1:]), "sent_s": round(when - begun, 4),
                            "back_s": round(came[text] - begun, 4) if text in came else None}) + "\n")
texts = [text for text, _ in back if text in sent]
waits = sorted(when - sent[text] for text, when in back if text in sent)
print(json.dumps({"echoes_sent": len(sent), "came_back": len(set(texts)), "came_back_twice": len(texts) - len(set(texts)),
                  "in_order": texts == sorted(texts), "other_answers": len(back) - len(texts),
                  "wait_ms_middle": round(waits[len(waits) // 2] * 1000, 1) if waits else None,
                  "wait_ms_longest": round(waits[-1] * 1000, 1) if waits else None}))' "$address" "$udp" "$seconds" "$out/echoes.jsonl" | tee "$out/echoes.json"
  # shellcheck disable=SC2016
  server ssh "$n" 'cd /root
    for _ in $(seq 1 100); do kill -0 "$(cat saver.pid)" 2> /dev/null || break; sleep 0.2; done
    pkill -P "$(cat saver.pid)" 2> /dev/null; kill "$(cat saver.pid)" 2> /dev/null; sleep 0.3
    ./save-cost go-on "$(cat monitor)" 1 > /dev/null 2>&1
    # Two instants more, so that a frame which the machine made by itself after the last save is not taken for one that is stuck.
    read -r region size < region
    ./save-cost still "$(cat monitor)" 1 "$region" "$size" 2 200000 > last.jsonl 2>&1
    echo "{\"saves\":$(grep -c still_us saves.jsonl),\"broken\":$(grep -c broken saves.jsonl),\"gate\":$(./save-cost look "$(cat monitor)" | head -n 1)}"' | tee "$out/saves.json" || true # ignored: judged below from what it wrote
  server ssh "$n" 'cat /root/saves.jsonl' > "$out/saves.jsonl" || true # ignored: a look for the record, not a step
  server ssh "$n" 'cat /root/saves-at.txt' > "$out/saves-at.txt" || true # ignored: a look for the record, not a step
  # What the machine kept on its send queue: fetched line by line, while the gate is opened again and again.
  # shellcheck disable=SC2016 # the server puts these in
  server ssh "$n" 'cd /root; nohup ./save-cost pump "$(cat monitor)" 1 1000 < /dev/null > /dev/null 2>&1 & sleep 0.3' || true # ignored: a look for the record, not a step
  python3 -I -c 'import socket, sys
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(1)
with open(sys.argv[3], "w", encoding="utf-8", newline="\n") as f:
    for line in range(4000):
        for _ in range(5):
            try:
                s.sendto(b"queues? %d" % line, (sys.argv[1], int(sys.argv[2]))); data = s.recvfrom(2048)[0]
            except OSError:
                continue
            if data.startswith(b"queues %d " % line):
                break
        else:
            f.write("the machine did not answer for line %d\n" % line); break
        text = data.split(b" ", 2)[2].decode("utf-8", "replace")
        if text == "end":
            break
        f.write(text + "\n")' "$address" "$udp" "$out/queue-look.txt" || true # ignored: a look for the record, not a step
  server ssh "$n" 'uname -r; vx version | head -1; cut -d" " -f1-3 /proc/loadavg' > "$out/server.txt" || true # ignored: a look for the record, not a step
  { date -u +%FT%TZ; echo "load of the computer under the server: $(cut -d' ' -f1-3 /proc/loadavg)"; } >> "$out/server.txt"
  server down "$n"
  step() { # step <jq test> <file> <what>
    if jq -e "$1" "$2" > /dev/null; then echo "ok   $3"; else echo "NOT  $3"; code=1; fi
  }
  {
    echo 'ok   the machine answers before the minute begins, while the gate is opened again and again'
    step '.echoes_sent > 0 and .came_back == .echoes_sent' "$out/echoes.json" "every echo came back: $(jq -r '"\(.came_back) of \(.echoes_sent)"' "$out/echoes.json")"
    if jq -e '.came_back == 0' "$out/echoes.json" > /dev/null; then
      echo '     nothing came back, so nothing is said of once and of the order'
    else
      step '.came_back_twice == 0 and .in_order' "$out/echoes.json" 'each once, and in the order in which they were sent'
    fi
    step ".saves >= $seconds and .broken == 0" "$out/saves.json" "a save a second, and none that broke: $(jq -r '"\(.saves) saves, \(.broken) broken"' "$out/saves.json")"
    step '.gate.waiting_to == .gate.next and .gate.lost == 0' "$out/saves.json" 'at the end no frame waits behind the gate, and none is counted lost'
    echo "     an echo waited $(jq -r '"\(.wait_ms_middle) ms in the middle and \(.wait_ms_longest) ms at the longest"' "$out/echoes.json") for its answer"
  } | tee "$out/steps.txt"
  grep -q '^NOT' "$out/steps.txt" && code=1
  sums=$(cd "$out" && find . -type f -print0 | sort -z | xargs -0 sha256sum)
  printf '%s\n' "$sums" > "$out/SHA256SUMS"
  return "$code"
}

case ${1:-}:$# in
  run:4 | run:5) shift; run "$@" ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/minute.sh" >&2; exit 2 ;;
esac
