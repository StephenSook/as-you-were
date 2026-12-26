#!/usr/bin/env bash
# A machine that crashes its server again and again, and two that do nothing wrong. Server <n> is one of tests/rounds/next.sh,
# ready. Its kernel gets a module that dies when a machine asks for it (next/guilty/guilty.c), in each of its Linuxes once
# the next second Linux is loaded, and one of the three machines asks once a minute.
#
#   guilty.sh machine <n> <folder>     it dies at work for that machine: the third crash keeps this one down, and the others
#                                      go on
#   guilty.sh interrupt <n> <folder>   it dies in an interrupt that only came then: no machine is to blame, all go on
#
# What both ends saw is in the folder, which is made here, and next/guilty/judge.py says whether it is as it has to be.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/guilty.sh" >&2; exit 2; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" >&2; }
on() { server ssh "$n" "$@"; }

[ $# = 3 ] || usage
kind=$1 n=$2 out=$3
case $kind in
  machine) call=0x41595701 ;;
  interrupt) call=0x41595702 ;;
  *) usage ;;
esac
mkdir "$out"
size=$(server console "$n" --size)

on 'mkdir -p /root/guilty; tar -x --no-same-owner -C /root/guilty; make -s -C /root/guilty >&2' < <(tar -C "$here/next/guilty" -c guilty.c Makefile)
on 'cat > /etc/systemd/system/guilty.service' << 'UNIT'
[Unit]
Description=For a test: this Linux dies when a machine asks for it
[Service]
ExecStart=/bin/sh -c 'until /usr/lib/raise/raise loaded; do sleep 1; done; insmod /root/guilty/guilty.ko; date -u +%%s >> /root/guilty/loaded; sync'
[Install]
WantedBy=multi-user.target
UNIT

make_machine() { # make_machine <name>: its program from standard input
  # shellcheck disable=SC2016 # this shell is on the server
  on 'cat > /root/program; disk=$(vx disk copy "$(cat /root/python.disk)" --json | jq -r .id); vx disk wait "$disk" >&2
    net=$(cat /root/guilty/net 2> /dev/null || vx network create --name guilty --json | jq -r .id | tee /root/guilty/net)
    id=$(vx machine create "$disk" --name '"$1"' --cpus 2 --memory 512M --net "eth0=$net" --wait --json \
      -- python -I -c "$(cat /root/program)" | jq -r .id)
    echo "$id $(vx port allocate ports tcp --to "$id:eth0:8080" --json | jq -r .port)"'
}
say 'three machines'
(printf 'CALL = %s\n' "$call"; cat "$here/next/guilty/ask.py" "$here/next/talk.py") | make_machine asks > "$out/asks"
make_machine other-1 < "$here/next/talk.py" > "$out/other-1"
make_machine other-2 < "$here/next/talk.py" > "$out/other-2"
address=$(server show "$n" | sed -n 's/^address=//p')
hears=()
for name in asks other-1 other-2; do
  read -r machine port < "$out/$name"
  [[ $machine =~ ^[a-zA-Z0-9_-]+$ && $port =~ ^[0-9]+$ ]] || { echo "no machine $name: $machine $port" >&2; exit 2; }
  python3 -I "$here/next/hear.py" "$address" "$port" "$out/heard-$name.jsonl" & hears+=($!)
done
# ignored: they may have ended already.
trap 'kill "${hears[@]}" 2> /dev/null || true' EXIT
sleep 5
say 'from here on the server dies when it is asked'
date +%s > "$out/begun"
on 'systemctl daemon-reload; systemctl enable --quiet --now guilty.service; sync'

# ignored: no answer comes while the server crashes, and before the first crash there is no such file.
crashes() { on 'wc -l < /keep/raise/crashes.jsonl' 2> /dev/null || true; }
end=$((SECONDS + 900))
while count=$(crashes); [ "${count:-0}" -lt 3 ]; do
  [ "$SECONDS" -lt "$end" ] || { say "only ${count:-no} crashes in 15 minutes"; break; }
  sleep 1
done
# ignored: after a crash the module is not there, and the service that loads it is off now.
[ "$kind" != interrupt ] || on 'systemctl disable --quiet --now guilty.service; rmmod guilty || true'
say "${count:-0} crashes. The server runs on for 100 s"
sleep 100
date +%s > "$out/ended"
for name in asks other-1 other-2; do
  read -r machine _ < "$out/$name"
  # ignored: judge.py reads what it said.
  on "vx machine get $machine --json" > "$out/$name.json" 2> "$out/$name.err" || true
done
on 'cat /keep/raise/crashes.jsonl' > "$out/crashes.jsonl"
on '/usr/lib/raise/raise status; echo "ended with $?"' > "$out/status.txt" 2>&1
on 'cat /run/raise/steps.txt' > "$out/steps.txt"
# ignored: they end by this signal, and judge.py reads what they heard.
kill -TERM "${hears[@]}"; wait "${hears[@]}" || true
server console "$n" --from "$size" | tr -d '\r' > "$out/console.txt"
python3 -I "$here/next/guilty/judge.py" "$kind" "$out"
