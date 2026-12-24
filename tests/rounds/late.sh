#!/usr/bin/env bash
# A public port that was given to a machine after the last list of the network is in the dead Linux' memory alone, and one
# witness is not enough to lead callers to a machine. How long do its callers wait after a crash, and what do they hear?
#
#   late.sh <n> [<result folder>]
#
# n is a server that next.sh made ready. The caller is this computer, which is outside of that server. A new machine gets
# two public ports: one that the list has, and one while nothing keeps the list any more, which is planted. A second later
# the server crashes. The caller opens a new connection to each port all the time, and the machine says its boot id. The
# round passes when both ports lead to the same start of the machine again, and no caller of the second one was refused.
#
# AYW_SERVER   the server's driver (tests/qemu/server.sh)
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# -ge 1 ] || { sed -n '5s/^# *//p' "$0" >&2; exit 2; }
n=$1 out=${2:-$(mktemp -d)}
server=${AYW_SERVER:-$here/../qemu/server.sh}
[ -f "$server" ] || { echo "$server is not there"; exit 2; }
mkdir -p "$out"
on() { bash "$server" ssh "$n" "$@" < /dev/null; }
address=$(bash "$server" show "$n" | sed -n 's/^address=//p')
[ "$(on 'cat /sys/kernel/kexec_crash_loaded')" = 1 ] || { echo "server $n has no second Linux: make it ready with next.sh"; exit 2; }

machine=$(on "set -e
  net=\$(vx network create --json | jq -r .id)
  disk=\$(vx disk copy \$(cat /root/python.disk) --json | jq -r .id)
  vx disk wait \$disk > /dev/null 2>&1
  vx machine create \$disk --cpus 1 --memory 512M --net eth0=\$net --wait --json -- python -I -c '
import socket
boot = open(\"/proc/sys/kernel/random/boot_id\", \"rb\").read()
door = socket.create_server((\"0.0.0.0\", 8082), backlog=1024)
while True:
    connection = door.accept()[0]
    try:
        connection.sendall(boot)
    except OSError:
        pass
    connection.close()
' 2> /dev/null | jq -r .id")
port() { on "vx port allocate ports tcp --to $machine:eth0:8082 --json | jq -r .port"; }
prober=''
tidy() {
  [ -z "$prober" ] || kill "$prober" 2> /dev/null || true # it may have ended
  on "vx machine stop $machine --wait; vx machine remove $machine" > /dev/null 2>&1 || true # ignored: the round counts
}
trap tidy EXIT

listed=$(port)
# shellcheck disable=SC2016 # for the server's own shell
on 'for i in $(seq 40); do /usr/lib/raise/raise-net status /keep/raise/net.json && exit; sleep 0.25; done; exit 1' > "$out/status.txt"
on 'systemctl stop raise-net'
late=$(port)
echo "server $address, machine $machine, port $listed is in the list, and PLANTED: port $late is not" | tee "$out/round.txt"
uptime > "$out/load.txt"
python3 -I "$here/late.py" probe "$address" "$listed" "$late" > "$out/heard.txt" &
prober=$!
sleep 3
before=$(on 'cat /proc/sys/kernel/random/boot_id')
python3 -c 'import time; print("crash", time.monotonic())' > "$out/crash.txt"
timeout 5 bash "$server" ssh "$n" 'echo c > /proc/sysrq-trigger' < /dev/null > /dev/null 2>&1 || true # it dies of it
ended=0
wait "$prober" || ended=$?
prober=''
for _ in $(seq 60); do
  now=$(on 'cat /proc/sys/kernel/random/boot_id' 2> /dev/null) || now=''
  [ -z "$now" ] || [ "$now" = "$before" ] || break
  sleep 1
done
for file in steps net; do on "cat /run/raise/$file.txt" > "$out/$file.txt"; done
[ "$ended" = 0 ] || { echo "INCOMPLETE the callers of a port heard nothing until the end"; exit 2; }
python3 -I "$here/late.py" judge "$out/heard.txt" "$out/crash.txt" "$listed" "$late" | tee "$out/verdict.txt"
