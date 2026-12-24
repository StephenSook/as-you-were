#!/usr/bin/env bash
# Only on this branch: does the second Linux come up on this kind of computer at all, and does a machine go on in it? What it
# prints was looked at once and is no result: only the judge in this folder says of a round that it passed.
#
#   comes-up.sh <n> <folder with our build, as release.sh packs it> <new folder for the raw files>
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
n=$1 build=$(cd "$2" && pwd) out=$3
server() { bash "$here/../qemu/server.sh" "$@"; }
say() { printf '%s comes-up: %s\n' "$(date -u +%T)" "$*"; }
mkdir -p "$out"
end() {
  local code=$?
  server console "$n" > "$out/console.txt" 2> /dev/null || true
  server ssh "$n" 'systemctl status --no-pager -l virtax-worker virtax-storage raise-arm raise-net; systemctl cat virtax-worker; journalctl -b --no-pager -u virtax-worker -u virtax-storage -u virtax-control | tail -200; dmesg | tail -60; vx machine list; lsmod | grep kvm; grep -r . /sys/module/kvm_intel/parameters; ls -la /keep /keep/machines /keep/worker; cat /proc/cmdline; lscpu' > "$out/end.txt" 2>&1 || true
  say "ended with $code"
  server down "$n" --hard || true
}
trap end EXIT

export SECOND=${SECOND:-2048}
bash "$here/next.sh" ready "$n" "$build"
address=$(server show "$n" | sed -n 's/^address=//p')
say 'starting a machine'
# shellcheck disable=SC2016 # the server puts these in
made=$(server ssh "$n" '
  set -e -o pipefail
  program=$(cat)
  net=$(timeout 30 vx network create --name plain --json | jq -r .id)
  machine=$(timeout 180 vx machine create "$(cat /root/python.disk)" --name plain --cpus 2 --memory 512M --net "eth0=$net" --wait --json \
    -- python -I -c "$program" | jq -r .id)
  timeout 30 vx port allocate ports tcp --to "$machine:eth0:8080" --json | jq -r "\"$machine \(.address) \(.port)\""' < "$here/plain_guest.py")
read -r machine at port <<< "$made"
say "machine $machine answers at $at:$port"
value=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
before=$(server ssh "$n" cat /proc/sys/kernel/random/boot_id)
python3 -I "$here/plain.py" ask "$address" "$port" 600 "$out/start.jsonl" "$value" --again
python3 -I "$here/plain.py" ask "$address" "$port" 1200 "$out/caller.jsonl" "$value" &
caller=$!
python3 -I "$here/plain.py" wait "$out/caller.jsonl" "$value" 600 40
server ssh "$n" 'virtax-worker --version; dmesg | tail -40; ls -la /root/raise; free -m; cat /proc/iomem | grep -i -A3 crash; journalctl -b -u raise-arm -u raise-net -u raise-state -u virtax-worker --no-pager | tail -80; grep -r . /sys/module/kvm_intel/parameters; lsmod | grep -i "kvm\|virtax"; raise-state arm; cat /proc/cpuinfo | sed -n 1,28p' > "$out/before.txt" 2>&1 || true
# What goes over the wire, seen from the side that asks.
sudo -n tcpdump -Z root -i any -n -s 96 -w "$out/wire.pcap" tcp port "$port" > "$out/tcpdump.txt" 2>&1 &
wire=$!
sleep 2
said=$(server crash "$n")
echo "$said"
from=$(sed -n 's/^console_from=//p' <<< "$said") asked=$(sed -n 's/^asked_ns=//p' <<< "$said")
for _ in $(seq "${WAIT:-240}"); do
  sleep 1
  kill -0 "$caller" 2> /dev/null || break
  last=$(tail -n 4 "$out/caller.jsonl" | jq -rs 'map(select(.answer).ns) | last // 0')
  [ $((last - asked)) -lt 60000000000 ] || break
done
kill "$caller" 2> /dev/null || true
wait "$caller" || true
sudo -n kill "$wire" 2> /dev/null || true
wait "$wire" || true
sudo -n tcpdump -n -tt -r "$out/wire.pcap" > "$out/wire.txt" 2> /dev/null || true
sudo -n rm -f "$out/wire.pcap"
say "Linux on the console after the crash: $(server console "$n" --from "$from" | grep -ac 'Linux version') times"
server ssh "$n" 'cat /proc/sys/kernel/random/boot_id; cat /proc/cmdline; uptime; free -m; vx machine list; dmesg | tail -60; journalctl -b --no-pager | tail -150; tail -n 3 /keep/raise/wakes.jsonl; ls -la /keep/raise /run/raise; echo TRACE; head -c 300000 /sys/kernel/tracing/trace' > "$out/after.txt" 2>&1 || say 'no login after the crash'
server ssh "$n" 'gzip -c /run/raise/room' > "$out/room.gz" 2> /dev/null || true
say "boot id before $before, after $(head -1 "$out/after.txt")"
jq -rs --argjson crash "$asked" '[.[] | select(.answer)] as $a | ($a | map(select(.ns < $crash))) as $b | ($a | map(select(.ns > $crash + 2e9))) as $l |
  "answers before \($b | length), later than 2 s after it \($l | length); first of these after \((($l[0].ns // 0) - $crash) / 1e9) s, count \($b[-1].answer.count) then \($l[0].answer.count // "none"), same start of the machine \($b[-1].answer.boot == ($l[0].answer.boot // "")); end: \(.[-1].end)"' "$out/caller.jsonl"
