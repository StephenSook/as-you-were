#!/usr/bin/env bash
# The unit of the storage server under a real systemd, when it cannot serve yet. After a crash another storage server serves
# the disks already and stands in the unit's group: it has to stay until the unit's own one can take over.
# Usage: disk-unit.sh [number of the virtual server]
# PROGRAM names virtax-worker of this tree. The virtual server is one of tests/qemu with --append "memmap=512M!1G", which
# gives it memory like the one that is kept. It has no virtax: only the program, its unit and our settings are put there, no
# machine has a disk, and the crash is a killed process. Writes that are open at the change are the test of disk.sh handover.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.." || exit 1
server=${SERVER:-tests/qemu/server.sh}
program=${PROGRAM:?names virtax-worker of this tree}
n=${1:-1}
passed=0 failed=0

on() { bash "$server" ssh "$n" "$1"; }
check() { # check <what> <wanted> <got>: two empty answers are no agreement
  if [[ -n $2 && $2 == "$3" ]]; then passed=$((passed + 1)); echo "ok    $1"; else
    failed=$((failed + 1)); printf 'FAIL  %s\n  wanted: %s\n  got:    %s\n' "$1" "$2" "$3"; fi
}

on 'systemctl kill --signal KILL virtax-storage; systemctl stop virtax-storage' 2> /dev/null
on 'cat > /usr/local/bin/virtax-worker.new && chmod 755 /usr/local/bin/virtax-worker.new && mv /usr/local/bin/virtax-worker.new /usr/local/bin/virtax-worker' < "$program" || exit 1
on 'cat > /etc/systemd/system/virtax-storage.service' < virtax/installer/node/systemd/virtax-storage.service || exit 1
on 'mkdir -p /etc/systemd/system/virtax-storage.service.d && rm -f /etc/systemd/system/virtax-storage.service.d/* && cat > /etc/systemd/system/virtax-storage.service.d/keep.conf' < virtax/worker/storage/systemd/keep.conf || exit 1
# shellcheck disable=SC2016 # they run over there
on 'set -e
mkdir -p /keep /etc/virtax /srv
mountpoint -q /keep || { mkfs.ext4 -q -F -b 4096 "$(echo /dev/pmem*)"; mount -o dax=always "$(echo /dev/pmem*)" /keep; }
find /keep/storage /var/lib/virtax/storage -mindepth 1 -delete 2> /dev/null || true # ignored: at the first start they are not there
rm -f /srv/pool /srv/pool.away /run/virtax/storage/raised
cat > /etc/virtax/storage.toml <<END
node = "worker-1"
local = "/var/lib/virtax/storage"
queues = 2
[pools.scratch]
file = "/srv/pool"
size = 268435456
END
cat > /usr/local/bin/disk-unit <<"END"
#!/bin/bash
unit=virtax-storage.service group=/sys/fs/cgroup/system.slice/virtax-storage.service
listens() { ss -xlpH src /run/virtax/storage/blocks.sock | grep -o "pid=[0-9]*" | grep -o "[0-9]*"; }
main() { systemctl show -p MainPID --value $unit; }
until_() { for _ in $(seq 600); do ! "$@" || return 0; sleep 0.1; done; return 1; }
serves() { [ "$(main)" != 0 ] && [ "$(listens)" = "$(main)" ]; }
tried() { [ "$(systemctl show -p NRestarts --value $unit)" -ge "$1" ]; }
case $1 in
  # The first life, its end, and what the second Linux starts: in the group of the unit, before the unit.
  crash)
    systemctl daemon-reload; systemctl reset-failed $unit 2> /dev/null; systemctl start $unit; until_ serves || exit 1
    systemctl kill --signal KILL $unit; systemctl stop $unit
    cat /proc/sys/kernel/random/boot_id > /run/virtax/storage/raised
    mkdir -p $group
    (echo $BASHPID > $group/cgroup.procs; exec env VIRTAX_LOG=info VIRTAX_KEEP_STORAGE=/keep/storage setsid /usr/local/bin/virtax-worker storage \
      --config /etc/virtax/storage.toml > /run/raised.log 2>&1 < /dev/null) &
    until_ listens > /dev/null; listens ;;
  tries) systemctl start --no-block $unit; until_ tried "$2"; systemctl show -p NRestarts --value $unit ;;
  serves) until_ serves && echo yes ;;
  listens) listens ;;
  runs) if kill -0 "$2" 2> /dev/null; then echo yes; else echo no; fi ;;
  in-group) cat $group/cgroup.procs 2> /dev/null | wc -l ;;
esac
END
chmod 755 /usr/local/bin/disk-unit' || exit 1

echo '== its pool is not there yet'
raised=$(on 'disk-unit crash')
check 'the one of the second Linux serves' 1 "$(wc -w <<< "$raised")"
on 'mv /srv/pool /srv/pool.away'
tries=$(on 'disk-unit tries 2')
check 'systemd started the one of the unit again and again' yes "$([[ $tries -ge 2 ]] && echo yes)"
check 'it says what is missing' yes "$(on 'journalctl -b -u virtax-storage --no-pager | grep -q "/srv/pool" && echo yes')"
check 'the other one is still there' yes "$(on "disk-unit runs $raised")"
check 'and serves' "$raised" "$(on 'disk-unit listens')"
echo '== its pool is there'
on 'mv /srv/pool.away /srv/pool'
check 'the one of the unit serves' yes "$(on 'disk-unit serves')"
check 'the other one has ended' no "$(on "disk-unit runs $raised")"
check 'nothing else is in the group' 1 "$(on 'disk-unit in-group')"
on 'systemctl stop virtax-storage'
check 'a stop of the unit leaves none' 0 "$(on 'disk-unit in-group')"

echo '== without our KillMode, as a control'
on 'sed -i /^KillMode=/d /etc/systemd/system/virtax-storage.service.d/keep.conf'
raised=$(on 'disk-unit crash')
check 'the one of the second Linux serves' 1 "$(wc -w <<< "$raised")"
on 'mv /srv/pool /srv/pool.away'
on 'disk-unit tries 1' > /dev/null
check 'systemd ends it with the one that cannot serve' no "$(on "disk-unit runs $raised")"
on 'systemctl stop virtax-storage; mv /srv/pool.away /srv/pool'
echo "passed $passed, failed $failed"
[[ $failed == 0 ]]
