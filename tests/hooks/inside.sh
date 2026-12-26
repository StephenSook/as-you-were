#!/usr/bin/env bash
# Runs in the test server, as root: what try.sh asks of the two hooks. Each line says when, and `right` or `WRONG` says
# whether it is what has to be. The folder it starts in holds processors.c.
# shellcheck disable=SC2329 # `check` calls what is named after its text
set -uo pipefail
notes=/etc/virtax/notes
wrong=0

say() { echo "$(date -u +%T.%3N) $*"; }
check() { # check <what has to be> <command...>
  local what=$1
  shift
  if "$@"; then say "right: $what"; else say "WRONG: $what"; wrong=1; fi
}
in_time() { # in_time <seconds> <command...>: whether it holds before so many seconds are over
  local end=$((SECONDS + $1))
  shift
  until "$@"; do [ "$SECONDS" -lt "$end" ] || return 1; sleep 0.2; done
}
all_the_time() { # the same, whether it holds through all of them
  local end=$((SECONDS + $1))
  shift
  while [ "$SECONDS" -lt "$end" ]; do "$@" || return 1; sleep 0.5; done
}
is() { [ "$(vx machine get "$1" --json | jq -r .phase)" = "$2" ]; }
waits() { vx machine get "$1" --json | jq -r '.waiting // empty'; }
waits_for() { grep -qF -- "$2" <<< "$(waits "$1")"; }
waits_not() { [ -z "$(waits "$1")" ]; }
linux_of() { vx machine exec "$1" -- cat /proc/sys/kernel/random/boot_id 2> /dev/null; }
answers() { [ -n "$(linux_of "$1")" ]; }
same_linux() { [ "$(linux_of "$1")" = "$2" ]; }
processors_of() { [ "$(vx machine exec "$1" -- nproc 2> /dev/null)" = "$2" ]; }
make() { # make <name> <cpus>: a machine with a disk of its own; it is not waited for
  local disk
  disk=$(vx disk copy "$(cat /root/python.disk)" --json | jq -r .id) && vx disk wait "$disk" > /dev/null
  vx machine create "$disk" --name "$1" --cpus "$2" --memory 256M --json -- sleep infinity | jq -r .id
}
note() { printf '%s\n' "$2" > "$notes/.new" && mv "$notes/.new" "$notes/$1.txt" && say "a note for $1: $2"; }
no_note() { mv "$notes/$1.txt" /root/hooks/ && say "the note for $1 is gone"; }
node_alive() { grep -q alive <<< "$(vx node list)"; }
worker_up() { in_time 60 systemctl is-active --quiet virtax-worker && in_time 60 node_alive; }

say "Linux $(uname -r)"
sha256sum "$(command -v virtax-worker)" "$(command -v virtax-vmm)"

echo '== a worker leaves a machine alone while a note says so'
mkdir -m 700 "$notes"
python3 -I - << 'PY'
import pathlib, re
file = pathlib.Path("/etc/virtax/worker.env")
said = file.read_text()
now, count = re.subn(r'^VIRTAX_WORKER_ARGS="?([^"\n]*)"?$', r'VIRTAX_WORKER_ARGS="\1 --machine-notes /etc/virtax/notes"', said, flags=re.M)
assert count == 1, said
file.write_text(now)
print(now.strip())
PY
systemctl restart virtax-worker
check 'the worker takes the flag' worker_up

plain=$(make plain 1) kept=$(make kept 1)
check 'a machine runs, no note is there' in_time 60 is "$plain" running
check 'and a second one' in_time 60 is "$kept" running
check 'which answers' in_time 30 answers "$kept"
linux=$(linux_of "$kept")
say "$kept runs Linux $linux"

note "$kept" 'I am copying its disk'
check 'the reason is shown within 10 s' in_time 10 waits_for "$kept" 'I am copying its disk'
vx machine get "$kept" | grep -E '^ *(ID|Name|Phase|Waiting for):'
vx machine stop "$kept" > /dev/null; vx machine stop "$plain" > /dev/null; say 'a stop is asked of both'
check 'the one without a note stops' in_time 30 is "$plain" stopped
check 'the one with a note runs on for 30 s more' all_the_time 30 is "$kept" running
check 'the reason is still shown' waits_for "$kept" 'I am copying its disk'
check 'it is the same Linux' same_linux "$kept" "$linux"

systemctl restart virtax-worker; say 'the worker is started again'
check 'the worker is there again' worker_up
check 'the machine runs on for 20 s' all_the_time 20 is "$kept" running
check 'the reason is shown' in_time 10 waits_for "$kept" 'I am copying its disk'
check 'it is the same Linux still' same_linux "$kept" "$linux"
no_note "$kept"
check 'the stop is carried out within 30 s' in_time 30 is "$kept" stopped
check 'no reason is left' in_time 10 waits_not "$kept"

note "$kept" 'I am repairing its disk'
vx machine start "$kept" > /dev/null; vx machine start "$plain" > /dev/null; say 'a start is asked of both'
check 'the one without a note runs' in_time 30 is "$plain" running
check 'the one with a note does not run for 20 s' all_the_time 20 is "$kept" stopped
check 'the reason is shown' waits_for "$kept" 'I am repairing its disk'
no_note "$kept"
check 'it runs within 30 s' in_time 30 is "$kept" running
check 'it answers' in_time 30 answers "$kept"

mv "$notes" "$notes.away"; say 'the folder of the notes is gone'
vx machine stop "$plain" > /dev/null; say 'a stop is asked of the one without a note'
check 'it is left alone as well, for 20 s' all_the_time 20 is "$plain" running
check 'and says why' waits_for "$plain" 'does not read'
waits "$plain"
mv "$notes.away" "$notes"; say 'the folder is there again'
check 'the stop is carried out within 30 s' in_time 30 is "$plain" stopped
vx machine stop "$kept" --wait > /dev/null

echo '== a monitor gives each processor to a device'
echo 'obj-m := processors.o' > Kbuild
check 'the test module is built' command make -C "/lib/modules/$(uname -r)/build" M="$PWD" -s modules
insmod processors.ko
ls -l /dev/test-processors
# The worker has no flag for it. It starts the program that --vmm names, so that one adds the monitor's flag.
cat > /usr/local/bin/vmm-with-device << 'SH'
#!/bin/sh
exec /usr/local/bin/virtax-vmm --processor-device /dev/test-processors "$@"
SH
chmod 755 /usr/local/bin/vmm-with-device
unit=/etc/systemd/system/virtax-worker.service.d/90-device.conf
mkdir -p "${unit%/*}"
{
  printf '[Service]\nExecStart=\n'
  systemctl cat virtax-worker | grep '^ExecStart=/usr/local/bin/virtax-worker' |
    sed 's#--vmm /usr/local/bin/virtax-vmm#--vmm /usr/local/bin/vmm-with-device#'
} > "$unit"
grep -o -- '--vmm [^ ]*' "$unit"
systemctl daemon-reload; systemctl stop virtax-worker
# No machine runs now. A monitor that the worker started ahead would take the next one without the device.
pgrep -x virtax-vmm | xargs -r kill
systemctl start virtax-worker
check 'the worker is there with it' worker_up
log() { journalctl -k -o short-monotonic --no-hostname --no-pager | grep 'test-processors: '; }
given() { [ "$(log | grep -c "$1: processor [0-9]* is [a-z_:]*kvm-vcpu:[0-9]*$")" = "$2" ]; }
closed() { [ "$(log | grep -c 'closed,')" = "$1" ]; }
open_now() { [ "$(sed -n 's/^processors [0-9]* \([0-9]*\) .*/\1/p' /proc/modules)" = "$1" ]; }

vx machine start "$plain" > /dev/null
check 'a machine starts' in_time 60 is "$plain" running
log
check 'its processor was given, and nothing else' in_time 5 given "$plain" 1
check 'the device is open, once' open_now 1
check 'the machine answers' in_time 30 answers "$plain"
wide=$(make wide 2)
check 'one with two processors starts' in_time 60 is "$wide" running
check 'both were given' in_time 5 given "$wide" 2
check 'it has both' in_time 30 processors_of "$wide" 2
linux=$(linux_of "$wide")
vx machine hibernate "$wide" --wait > /dev/null
check 'it is hibernated, and its two are let go' in_time 10 open_now 1
vx machine wake "$wide" --wait > /dev/null
check 'it is awake, and both were given again' in_time 5 given "$wide" 4
check 'it is the same Linux' same_linux "$wide" "$linux"
vx machine stop "$wide" --wait > /dev/null; vx machine stop "$plain" --wait > /dev/null
check 'both are stopped, and nothing holds the device' in_time 10 open_now 0

echo 1 > /sys/module/processors/parameters/refuse; say 'the device refuses processor 1 from now on'
vx machine start "$wide" > /dev/null; vx machine start "$plain" > /dev/null
check 'the one with two processors says why it does not start' in_time 30 waits_for "$wide" 'refused processor 1'
waits "$wide"
check 'the reason of the device is in it' waits_for "$wide" 'this test refuses it'
check 'it does not run' is "$wide" stopped
check 'the one with one processor runs' in_time 30 is "$plain" running
check 'only that one holds the device' open_now 1
echo -1 > /sys/module/processors/parameters/refuse; say 'the device takes all again'
check 'the other one starts by itself' in_time 180 is "$wide" running
check 'both hold the device' open_now 2

before=$(log | grep -c 'closed,')
victim=$(pgrep -x virtax-vmm | while read -r p; do
  [ "$(find "/proc/$p/fd" -lname 'anon_inode:kvm-vcpu*' | wc -l)" = 2 ] && echo "$p"
done)
kill -9 "$victim"; say "monitor $victim of the one with two processors is killed"
check 'its device is closed by its end alone' in_time 10 closed "$((before + 1))"
log
for machine in "$wide" "$plain"; do vx machine stop "$machine" --force --wait > /dev/null; done
check 'at the end nothing holds the device' in_time 20 open_now 0
check 'and the module can go' rmmod processors
say "over, $([ "$wrong" = 0 ] && echo 'all right' || echo 'NOT ALL RIGHT')"
exit "$wrong"
