#!/usr/bin/env bash
# One crash of a server on which a release is installed as its owner installs it, while its one machine is the one of
# odd/odd.c: made with vx, run by virtax's worker, and brought back by the installed second Linux. cpu.sh has the same
# machine under programs of this test. count.py judges both.
#
#   installed.sh <n> <build> <new folder>    server n of tests/qemu/server.sh was made ready with this build by
#                                            tests/rounds/next.sh. Raw output into the new folder
#
# LISTENER is the program cpu-round of this folder, built. virtax shows a machine's console to its owner only after its
# own program in the machine has said that it is up, and this one has none, so the listener asks the monitor itself.
# Without CRASH=no the server crashes. With it, everything but the crash is done, and nothing is judged. With
# CRASH=change:<version> nobody crashes it: it is told to go over to that Linux (raise patch).
# Exit code: 0 it is as it has to be, 1 it is not, 2 the round is not complete or not valid.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# = 3 ] && [ -f "$2/raise/bin/release" ] && [ -x "${LISTENER:-}" ] && [ ! -e "$3" ] || { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/installed.sh" >&2; exit 2; }
n=$1 build=$2
mkdir "$3"
to=$(cd "$3" && pwd)
work=$(mktemp -d)
# shellcheck disable=SC2064 # this very folder
trap "rm -r -- '$work'" EXIT
server() { bash "${SERVER:-$here/../../qemu/server.sh}" "$@"; }
on() { server ssh "$n" "$@"; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" >&2; }
listen() { # listen <seconds> <file>: what the machine says on its console. It says everything again every two seconds
  on "/root/listener listen /run/virtax/vmm $1" > "$2" 2>&1 || true # ignored: what is heard says whether it was enough
}
bring() { # the listener is put on the server, before the crash and again after it: what was written shortly before may be empty then
  on 'cat > /root/listener && chmod 755 /root/listener' < "$LISTENER"
}
hears() { # hears <file>: whether this has a whole piece of what it says again
  [ "$(grep -c '^odd: turn=' "$1")" -ge 3 ]
}

# The programs of the server are those of the build, and the installed ones are held against their own list by raise.
on 'cat /usr/lib/raise/release' | cmp - "$build/raise/bin/release" || { echo 'another build is installed there' >&2; exit 2; }

bring

# virtax starts each machine with one kernel file of its own. This one lies over it until the next start of the server, and
# no file of the release is changed. A machine that is brought back starts no kernel.
# Where KVM does not list the last branches as part of a machine, nothing gives them back (raise/state/src/msrs.rs), and it leaves
# them alone.
lists=$(on '/usr/lib/raise/raise-state places' | sed -n 's/^msrs \(.*\)/ \1 /p')
[ -n "$lists" ] || { echo 'the reader does not say what KVM lists' >&2; exit 2; }
listed=(); [[ $lists == *' 1d9 '* ]] || listed=(-DLISTED=1)
bash "$here/odd/build.sh" "$work/odd" -DAGAIN=1 "${listed[@]}"
on 'cat > /root/odd && mount --bind /root/odd /usr/share/virtax/guest/bzImage' < "$work/odd"
# It has no program of virtax's in it that could say that it is up, so nobody waits for that.
# shellcheck disable=SC2016 # the server's shell reads this
machine=$(on 'disk=$(vx disk copy "$(cat /root/python.disk)" --json | jq -r .id) && vx disk wait "$disk" > /dev/null &&
  vx machine create "$disk" --name odd --cpus 1 --memory 256M --json | jq -r .id')
[ -n "$machine" ] || { echo "virtax made no machine: a kept region of 1 GiB can have too little room for it (REGION of next.sh)" >&2; exit 2; }
say "the machine is $machine"
for _ in $(seq 60); do
  listen 6 "$to/before.txt"
  ! hears "$to/before.txt" || break
done
hears "$to/before.txt" || { say "nothing is heard of the machine: $(tail -n 2 "$to/before.txt")"; on "vx machine get $machine" >&2; exit 2; }
for _ in $(seq 60); do
  on '/usr/lib/raise/raise status; echo "raise status ends with $?"' > "$to/status.txt"
  ! grep -q '^raise status ends with 0$' "$to/status.txt" || break
  sleep 1
done
notifiers=$(on cat /sys/module/kernel/parameters/crash_kexec_post_notifiers)
boot=$(on cat /proc/sys/kernel/random/boot_id)
{ on 'uname -r; sed -n "s/^model name.*: //p" /proc/cpuinfo | head -1; cat /usr/lib/raise/release'
  (cd "$work" && sha256sum odd); } > "$to/where.txt"
if [ "${CRASH:-yes}" = no ]; then say 'no crash was asked for'; exit 0; fi

sleep $((2 + RANDOM % 3)).$((RANDOM % 1000))
from=$(server console "$n" --size)
by=()
[ "${CRASH:-yes}" = yes ] || by=(--by "$CRASH")
server crash "$n" "${by[@]}" > "$to/crash.txt"
for _ in $(seq 240); do
  now=$(on cat /proc/sys/kernel/random/boot_id 2> /dev/null || true) # ignored: no answer is asked again, up to the end of the loop
  [ -z "$now" ] || [ "$now" = "$boot" ] || break
  sleep 0.5
done
# Its bytes are in the memory that ends with a crash, and an empty program says nothing and no word of why.
on 'stat -c "%s bytes of the listener were left" /root/listener' > "$to/listener.txt" || true # ignored: it only says why it is brought again
bring
since=$(on "cut -d' ' -f1 /proc/uptime")
for _ in $(seq 10); do
  listen 12 "$to/after.txt"
  ! hears "$to/after.txt" || break
done
until=$(on "cut -d' ' -f1 /proc/uptime")
on 'cat /run/raise/steps.txt' > "$to/steps.txt" || true # ignored: an empty file is counted as no answer
# shellcheck disable=SC2016 # the server's shell reads this
on 'for monitor in $(pgrep -x virtax-vmm); do sha256sum < "/proc/$monitor/exe"; tr "\0" " " < "/proc/$monitor/cmdline"; echo; done' > "$to/monitors.txt"
on "grep -F '$boot' /keep/raise/wakes.jsonl" > "$to/wake.jsonl" || true # ignored: an empty file is counted as no answer
server console "$n" --from "$from" | tr -d '\r' |
  sed -E "s/([0-9]{1,3}\.){3}[0-9]{1,3}/(address)/g; s/(X\.509 cert '.*: )[0-9a-f]{40}'/\1(hash)'/; /operation=.profile_load./d" > "$to/console.txt"
faults=0
server faults "$n" --from "$from" > "$to/faults.txt" || faults=$?
python3 -I - "$since" "$until" "$boot" "$notifiers" "$faults" "$machine" > "$work/round.json" <<'PY'
import json, sys, time
since, until, boot, notifiers, faults, machine = sys.argv[1:]
print(json.dumps({"kind": "1-odd-installed", "processors": 1, "boot": boot, "notifiers": notifiers, "faults": int(faults), "seed": 0,
                  "machine": machine, "watched_ms": round((float(until) - float(since)) * 1000),
                  "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}))
PY
mv "$work/round.json" "$to/"
(cd "$to" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) > "$work/sums"
mv "$work/sums" "$to/SHA256SUMS"
python3 -I "$here/count.py" "$to"
