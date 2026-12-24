#!/usr/bin/env bash
# After a comeback virtax's own programs start beside machines that run already, and open the network anew that raise-net
# has put back in haste. Is a packet lost in that change, or a connection?
#
#   again.sh <worker> <ingress node> <caller> <machine> <public address> <public TCP port> <public UDP port>
#
# The first three are numbers of servers (tests/qemu/server.sh), the first two the same for a virtax on one server. The
# machine runs on that worker and has a python3. Its port 8082 is public by TCP and its port 8081 by UDP. The caller is
# outside of virtax and has the program vx, or VX names the server that has it.
# No crash here, so that nothing else can lose a packet: virtax' maps and programs are taken away and put back as after a
# crash, with the server's own program for its cards stopped, as in the second Linux. Then that one starts (`cards`), and
# then virtax (`again`). `plain` is a new start of virtax without all that, for comparison. `planted` takes the machine's
# tap down for a moment: a run that sees nothing there is no test.
# RAISE_NET   the program (default: raise/net/target/x86_64-unknown-linux-gnu/release/raise-net)
# SERVER      tests/qemu/server.sh
# OUT         folder for the results
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# = 7 ] || { sed -n '5s/^# *//p' "$0" >&2; exit 2; }
worker=$1 ingress=$2 caller=$3 machine=$4 address=$5 tcp=$6 udp=$7
server=${SERVER:-$here/../qemu/server.sh}
program=${RAISE_NET:-$here/../../raise/net/target/x86_64-unknown-linux-gnu/release/raise-net}
for file in "$server" "$program"; do
  [ -f "$file" ] || { echo "$file is not there"; exit 2; }
done
out=${OUT:-$(mktemp -d)}
mkdir -p "$out"
on() { local n=$1; shift; bash "$server" ssh "$n" "$@" < /dev/null; }
into() { bash "$server" ssh "$1" "cat > $2"; }

servers=("$worker")
[ "$worker" = "$ingress" ] || servers+=("$ingress")
for n in "${servers[@]}"; do
  into "$n" /root/raise-net < "$program"
  on "$n" 'chmod 755 /root/raise-net'
done
into "$caller" /root/again.py < "$here/again.py"
into "${VX:-$caller}" /root/again.py < "$here/again.py"
outside=$(on "$caller" "ip -j route get $address" | jq -r '.[0].prefsrc')
tap=$(on "$worker" 'ls /sys/fs/bpf/virtax-net/taps')
[ "$(wc -w <<< "$tap")" = 1 ] || { echo "that worker has to have this one machine and no other: $tap"; exit 2; }

# The numbers of the programs that packets go through. They change when a network is opened anew.
programs() {
  # shellcheck disable=SC2016
  on "$1" '$(ls /usr/lib/linux-tools-*/bpftool | tail -1) -j link show | jq -c "[.[] | select(.type == \"tcx\") | .prog_id] | sort"'
}
units() { [ "$1" != "$worker" ] || echo virtax-worker; [ "$1" != "$ingress" ] || echo virtax-ingress; }
# opened_anew <phase> <server> <programs before>: waits until packets go through other programs, and then for what may
# still get lost after that.
opened_anew() {
  local now
  for _ in $(seq 120); do
    now=$(programs "$2")
    [ "$now" = "$3" ] || break
    sleep 0.5
  done
  sleep 6
  now=$(programs "$2")
  echo "{\"phase\": \"$1\", \"before\": $3, \"after\": $now}" >> "$out/programs.txt"
}
phase() { echo "phase $1" >&"${COPROC[1]}"; echo "$(date -u +%T.%N) $1" >> "$out/phases.txt"; }
running() { on "$1" "for i in \$(seq 100); do systemctl is-active -q $(units "$1" | xargs) && exit; sleep 0.1; done; exit 1"; }

answered() {
  local line
  while read -r -t 90 -u "$told" line; do [ "$line" = ready ] && return; done
  cat "$out/caller-errors.txt" "$out/machine.txt"
  return 1
}

# Whatever happens, these servers go on with what they had.
well() {
  for n in "${servers[@]}"; do on "$n" "systemctl start systemd-networkd $(units "$n" | xargs)" || true; done # ignored: why it ended counts
}
trap well EXIT

coproc bash "$server" ssh "$caller" "python3 -I /root/again.py caller $address $tcp $udp" 2> "$out/caller-errors.txt"
exec {told}<&"${COPROC[0]}"
read -r -t 30 -u "$told" line || { cat "$out/caller-errors.txt"; exit 1; }
on "${VX:-$caller}" "vx machine exec $machine -- python3 -c \"\$(cat /root/again.py)\" machine $outside" > "$out/machine.txt" 2>&1 ||
  { cat "$out/machine.txt"; exit 1; }
answered

phase still
sleep 5
for n in "${servers[@]}"; do
  phase "plain-$n"
  before=$(programs "$n")
  # shellcheck disable=SC2046
  on "$n" "systemctl restart $(units "$n" | xargs)"
  running "$n"
  opened_anew "plain-$n" "$n" "$before"
done
for n in "${servers[@]}"; do
  phase "put-$n"
  on "$n" "set -e; /root/raise-net take /root/again.json
    systemctl stop $(units "$n" | xargs) systemd-networkd.socket systemd-networkd
    rm -r \$(ls -d /sys/fs/bpf/virtax-net /sys/fs/bpf/virtax-ingress /sys/fs/bpf/virtax-single-node 2> /dev/null)
    RAISE_BOOT=\$(cat /proc/sys/kernel/random/boot_id) nohup /root/raise-net put /root/again.json" > "$out/put-$n.txt" 2>&1
  sleep 3
  # The connections of before are not put back here: that needs a dead Linux to read them from. So these are new ones.
  echo anew >&"${COPROC[1]}"
  answered
  phase "cards-$n"
  on "$n" 'systemctl start systemd-networkd; /usr/lib/systemd/systemd-networkd-wait-online --timeout 30'
  sleep 3
  phase "again-$n"
  before=$(programs "$n")
  on "$n" "systemctl start $(units "$n" | xargs)"
  running "$n"
  opened_anew "again-$n" "$n" "$before"
done
phase planted
on "$worker" "ip link set $tap down; sleep 0.1; ip link set $tap up"
sleep 3
echo end >&"${COPROC[1]}"
while read -r -u "$told" line; do
  [[ $line == phase* ]] || echo "$line"
done > "$out/told.json"
python3 -I - "$here" "$out/told.json" "$out/programs.txt" << 'JUDGE' | tee "$out/verdict.txt"
import json, sys
sys.path.insert(0, sys.argv[1])
from again import lacks
told = json.load(open(sys.argv[2]))
programs = [json.loads(line) for line in open(sys.argv[3])]
bad = False
# Where the programs are the same as before, virtax has not opened its network, and that phase has shown nothing.
for part in programs:
    if not part["before"] or not part["after"] or set(part["before"]) & set(part["after"]):
        print(f"{part['phase']}: virtax did not open its network anew: programs {part['before']}, then {part['after']}")
        bad = True
for name, part in told.items():
    found = lacks(part)
    silence = max(way.get("longest_silence_ms", 0) for way in part.values() if isinstance(way, dict))
    print(f"{name}: {part['seconds']} s, longest silence {silence} ms, " + ("; ".join(found) or "nothing lost"))
    kind = name.partition("-")[0]
    # Neither what `put` does to a network at work is the question, nor what virtax itself does without it.
    bad |= {"planted": not found, "put": False, "plain": False}.get(kind, bool(found))
print("FAIL" if bad else "PASS")
sys.exit(bad)
JUDGE
