#!/usr/bin/env bash
# Virtax' module names the memory of machines by counting from 1 at each start of the server, and the worker keeps the names
# in a record that outlives the start. Does a machine get a name then that another one's record still has, and what
# becomes of a stop after that?
#
#   names.sh <n> <restart|reset> <result folder>
#
# n is a server of tests/qemu/server.sh that has only just been made, with virtax as its makers publish it
# (server.sh up <n> --fresh --virtax release). It gets MACHINES machines (3), one after the other. Then it is started again
# in the ordinary way, or by a reset without a word to any program. When all machines run again the names in the worker's
# record are compared, and each machine is stopped, for at most 60 seconds, in the order in which they were made. This is
# no round and has no verdict: it says whether two machines had one name, how each stop ended, and whether the machines that
# were not stopped yet ran on.
#
# AYW_SERVER   the server's driver (tests/qemu/server.sh)
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
{ [ $# = 3 ] && [[ $2 = restart || $2 = reset ]]; } || { sed -n '6s/^# *//p' "$0" >&2; exit 2; }
n=$1 how=$2 out=$3
server=${AYW_SERVER:-$here/../qemu/server.sh}
[ -f "$server" ] || { echo "$server is not there"; exit 2; }
mkdir -p "$out"
on() { bash "$server" ssh "$n" "$@" < /dev/null; }
boot() { on 'cat /proc/sys/kernel/random/boot_id'; }
record() { on 'cat /var/lib/virtax/worker/held.json' > "$out/$1.json"; }
# Each machine with the names that the record has for it.
names() { jq -r 'to_entries[] | "\(.key) \([.value.regions[].name] | join(" "))"' "$out/$1.json"; }
inside() { on "vx machine exec $1 -- cat /proc/sys/kernel/random/boot_id" 2> /dev/null; }

# shellcheck disable=SC2016 # for the server's own shell
on 'sha256sum $(command -v virtax-worker) $(command -v virtax-vmm); modinfo -F srcversion virtax_host' > "$out/programs.txt"
[ -z "$(on 'vx machine list --json | jq -r .machines[].id')" ] || { echo "there are machines on server $n"; exit 2; }
machines=()
for _ in $(seq "${MACHINES:-3}"); do
  # shellcheck disable=SC2016 # for the server's own shell
  machines+=("$(on 'set -e
    net=$(vx network create --json | jq -r .id)
    disk=$(vx disk copy $(cat /root/python.disk) --json | jq -r .id)
    vx disk wait $disk > /dev/null 2>&1
    vx machine create $disk --cpus 1 --memory 512M --net eth0=$net --wait --json -- sleep infinity 2> /dev/null | jq -r .id')")
  [ -n "${machines[-1]}" ] || { echo "INCOMPLETE server $n makes no machine"; exit 2; }
done
printf '%s\n' "${machines[@]}" > "$out/machines.txt"
record before
[ -z "$(names before | cut -d' ' -f2- | tr ' ' '\n' | sort | uniq -d)" ] || { echo 'INCOMPLETE two machines have one name before the start'; exit 2; }

was=$(boot)
case $how in
  restart) on 'systemctl reboot' > /dev/null 2>&1 || true ;; # ignored: the connection ends with the server
  reset) timeout 5 bash "$server" ssh "$n" 'echo b > /proc/sysrq-trigger' < /dev/null > /dev/null 2>&1 || true ;; # ignored: the same
esac
for _ in $(seq 240); do
  now=$(boot 2> /dev/null) || now=''
  [ -z "$now" ] || [ "$now" = "$was" ] || break
  sleep 0.5
done
[ -n "$now" ] && [ "$now" != "$was" ] || { echo 'INCOMPLETE the server did not come back'; exit 2; }
declare -A runs
for machine in "${machines[@]}"; do
  for _ in $(seq 180); do
    runs[$machine]=$(inside "$machine") || runs[$machine]=''
    [ -z "${runs[$machine]}" ] || break
    sleep 1
  done
  [ -n "${runs[$machine]}" ] || { echo "INCOMPLETE $machine did not start again"; exit 2; }
done
record after
met=$(names after | cut -d' ' -f2- | tr ' ' '\n' | sort | uniq -d | xargs)
{
  echo "before the $how:"
  names before
  echo "after it:"
  names after
  echo "names that two machines have: ${met:-none}"
  for machine in "${machines[@]}"; do
    began=$(date +%s%N) ended=0
    on "timeout 60 vx machine stop $machine --wait" >> "$out/stops.txt" 2>&1 || ended=$?
    unset "runs[$machine]"
    echo "stop of $machine: ended with $ended after $((($(date +%s%N) - began) / 1000000)) ms"
    for other in "${!runs[@]}"; do
      [ "$(inside "$other")" = "${runs[$other]}" ] || echo "$other DOES NOT RUN ON after it"
    done
  done
  sleep 15
  record end
  echo "15 s later the record has: $(jq -c 'keys' "$out/end.json")"
} | tee "$out/said.txt"
# shellcheck disable=SC2016 # for the server's own shell
on 'journalctl -b --no-pager -o short-monotonic -u virtax-worker | grep -E "region|the machine runs|is ended|waiting for|no longer on"' > "$out/worker.txt" || true # ignored: it is only kept
