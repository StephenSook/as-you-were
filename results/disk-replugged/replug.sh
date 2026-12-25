#!/usr/bin/env bash
# replug.sh <worker> <other worker> [seconds between the unplug and the plug, 0.2] [same]
#
# Shows whether a disk loses flushed writes when it is plugged in again while virtax is still letting it go:
#   write round 1 on <worker>, unplug, wait, plug into a second machine on <worker>, write round 2 and flush it,
#   unplug, plug into a machine on <other worker>, read. Try 0.2 first, then 8 as the control.
#   With "same" as the fourth argument, the second plug is into the first machine again.
#
# Needs: a cluster with two workers that share one pool, and that may fetch docker.io/library/python:3.12-alpine.
#   bash, jq and vx here, vx signed in with a key that may make machines, disks and networks and choose the worker.
#   About 3 GB free in the pool and on each worker's own drive, and 1 GB of memory on <worker>, 512 MB on the other.
# Takes one to two minutes. Prints LOST or ALL THERE at the end and ends with 1 or 0, with 2 when it could not tell.
#   ALL THERE with 0.2 can also mean that the pool had everything before the last unplug: then it says nothing.
# Makes three machines, five disks and one network (two and four with "same"), all named replug, and takes them away at
#   the end, also after an error. It goes by the ids that it was given when it made them and touches nothing else.
set -euo pipefail
[ $# -ge 2 ] && [ "$1" != "$2" ] && [ "${4:-same}" = same ] || { sed -n '2,/^set /s/^# \{0,1\}//p' "$0"; exit 2; }
here=$1 there=$2 gap=${3:-0.2} way=${4:-second} mib=1000 machines=() disks=() net='' began=$SECONDS
for tool in vx jq; do command -v "$tool" > /dev/null || { echo "$tool has to be here"; exit 2; }; done

# shellcheck disable=SC2329 # the trap calls it
gone() { # gone <kind> <id>: it can be removed once virtax is done with it, so it is asked for up to a minute
  for _ in $(seq 60); do vx "$1" remove "$2" > /dev/null 2>&1 && return; sleep 1; done
  echo "left: $1 $2"
}
# shellcheck disable=SC2329 # the trap calls it
away() {
  local code=$? id
  set +eu
  echo "taking away what this script made"
  for id in "${machines[@]}"; do vx machine stop "$id" --force > /dev/null; done
  for id in "${machines[@]}"; do gone machine "$id"; done
  for id in "${disks[@]}"; do gone disk "$id"; done
  [ -z "$net" ] || gone network "$net"
  echo "$((SECONDS - began)) s in all"
  exit "$code"
}
trap away EXIT
trap 'exit 2' ERR INT TERM

in_guest='
import os, struct, sys, time
what, round_, mib = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
def find():  # the disk is the one of 1027 MiB; a container has no /dev entry for it
    for name in os.listdir("/sys/block"):
        if int(open(f"/sys/block/{name}/size").read()) * 512 == 1027 << 20:
            return name
end = time.time() + 60
while not (name := find()):
    if time.time() > end: sys.exit("the disk did not come")
    time.sleep(0.05)
if not os.path.exists("/dev/" + name):
    os.mknod("/dev/" + name, 0o60600, os.makedev(*map(int, open(f"/sys/block/{name}/dev").read().split(":"))))
disk = os.open("/dev/" + name, os.O_RDWR)
if what == "write":  # each block of 4096 bytes begins with the round and with its own number
    rest = os.urandom(4080)
    for at in range(mib):
        os.pwrite(disk, b"".join(struct.pack("<QQ", round_, at * 256 + i) + rest for i in range(256)), at << 20)
    os.fsync(disk)
    print("round", round_, "written and flushed:", mib * 256, "blocks")
else:
    now = before = other = 0
    for at in range(mib):
        got = os.pread(disk, 1 << 20, at << 20)
        for i in range(256):
            of, number = struct.unpack_from("<QQ", got, i << 12)
            if number == at * 256 + i and of == round_: now += 1
            elif number == at * 256 + i and of == round_ - 1: before += 1
            else: other += 1
    print("read:", now, "blocks of round", round_, "(flushed last),", before, "of round", round_ - 1, "(before it),", other, "of neither")
'
in_it() { vx machine exec "$1" --no-terminal -- python3 -c "$in_guest" "$2" "$3" "$mib" | tr -d '\r'; }
machine() { # machine <worker>: its id goes to $made
  made=$(vx disk copy "$image" --name replug --json | jq -er .id); disks+=("$made"); vx disk wait "$made" > /dev/null
  made=$(vx machine create "$made" --name replug --on "$1" --cpus 1 --memory 512M --net "eth0=$net" --json \
    -- python3 -c 'import time; time.sleep(1e6)' | jq -er .id); machines+=("$made")
  for _ in 1 2 3; do timeout 60 vx machine wait "$made" running > /dev/null && return; done
  echo "the machine $made does not run"; exit 2
}

vx version; echo "worker $here, other worker $there, $gap s, plugged into the $way machine"
image=$(vx disk from-image docker.io/library/python:3.12-alpine --name replug --json | jq -er .id); disks+=("$image"); vx disk wait "$image" > /dev/null
net=$(vx network create --name replug --json | jq -er .id)
machine "$here"; one=$made; two=$one; [ "$way" = same ] || { machine "$here"; two=$made; }; machine "$there"; far=$made
disk=$(vx disk create 1027M --name replug --json | jq -er .id); disks+=("$disk"); vx disk wait "$disk" > /dev/null
echo "the disk is $disk"

vx machine plug "$one" block data "$disk" > /dev/null; in_it "$one" write 1
vx machine unplug "$one" data > /dev/null
sleep "$gap"
vx machine plug "$two" block data "$disk" > /dev/null; in_it "$two" write 2
vx machine unplug "$two" data > /dev/null
for try in $(seq 240); do
  said=$(vx machine plug "$far" block data "$disk" 2>&1) && break
  [ "$try" != 1 ] || echo "$there does not get it yet: $said" | head -1
  [ "$try" != 240 ] || { echo "$there never got it: $said"; exit 2; }
  sleep 0.25
done
echo "$there has the disk at try $try"
got=$(in_it "$far" read 2); echo "$got"; sleep 20; echo "20 s later: $(in_it "$far" read 2)"
vx machine unplug "$far" data > /dev/null
case $got in
  "read: $((mib * 256)) "*) echo "ALL THERE"; code=0 ;;
  "read: "*) echo "LOST: blocks that were flushed as round 2 are not there"; code=1 ;;
  *) code=2 ;;
esac
exit "$code"
