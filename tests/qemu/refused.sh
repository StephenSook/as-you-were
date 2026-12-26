#!/usr/bin/env bash
# A server whose kept disk is refused at its start: do its machines run all the same, does each one say that it is not
# protected, and does a crash in that state end them without anything of an earlier start coming back? What happens when the
# ordinary memory in the disk's place is full? And is all as before once a person has made a new disk?
#
#   refused.sh <n> [<result folder>]
#
# n is a server of server.sh on which a second Linux waits: place/restarts.sh <n> 1 makes one.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[[ $# -ge 1 && $1 =~ ^[1-9]$ ]] || { sed -n '6s/^# *//p' "$0" >&2; exit 2; }
n=$1 out=${2:-$(mktemp -d)} passed=0 bad=0
mkdir -p "$out"
# A quarter of an hour is longer than all that is asked here takes. Without it one call that never comes back holds the test.
on() { timeout 900 bash "${SERVER:-$here/server.sh}" ssh "$n" "$1" < /dev/null; }
check() { # check <what> <wanted> <got>: two empty answers are no agreement
  if [ -n "$2" ] && [ "$2" = "$3" ]; then echo "ok    $1"; passed=$((passed + 1)); else echo "FAIL  $1: wanted $2, got $3"; bad=$((bad + 1)); fi
}
boot() { on 'cat /proc/sys/kernel/random/boot_id' 2> /dev/null; }
ends() { # ends <what is written into the kernel's own trigger>: the server ends at once and another Linux answers
  local was now
  was=$(boot)
  timeout 10 bash "${SERVER:-$here/server.sh}" ssh "$n" "taskset -c 1 sh -c 'echo $1 > /proc/sysrq-trigger'" < /dev/null > /dev/null 2>&1
  for _ in $(seq 240); do
    now=$(boot)
    [ -z "$now" ] || [ "$now" = "$was" ] || return 0
    sleep 1
  done
  echo 'the server does not answer any more'
  exit 1
}
# shellcheck disable=SC2016 # for the server's own shell
make() { # make <words for vx machine create>: one with a disk of its own
  on 'set -e; [ -s net ] || vx network create --json | jq -r .id > net
    disk=$(vx disk copy $(cat /root/python.disk) --json | jq -r .id)
    vx disk wait $disk > /dev/null 2>&1
    timeout 180 vx machine create $disk --cpus 1 --memory 256M --net eth0=$(cat net) --json '"$1"' -- sleep infinity | jq -r .id'
}
inside() { on "vx machine exec $1 -- cat /proc/sys/kernel/random/boot_id" 2> /dev/null; }
waits() { on "vx machine get $1 --json | jq -r '.waiting // empty'"; }
until_true() { # until_true <seconds> <command...>
  local end=$((SECONDS + $1))
  shift
  until "$@"; do [ "$SECONDS" -lt "$end" ] || return 1; sleep 1; done
}
runs() { [ -n "$(inside "$1")" ]; }
status() { # status <name>: how it ends, and its first line
  on 'raise status > status; echo $? >> status; cat status' > "$out/$1.txt"
  echo "$(tail -1 "$out/$1.txt") $(sed -n '1s/.*: //p' "$out/$1.txt")"
}
says() { grep -c -- "$2" "$out/$1.txt"; } # says <name> <what>
disk() { on 'sha256sum /dev/pmem0'; }
is_protected() { on 'raise loaded > /dev/null'; }

until_true 180 is_protected || { echo "no second Linux waits on server $n"; exit 2; }
usual=$(make --wait) strict=$(make '--wait --label recovery=strict')
[ -n "$usual" ] && [ -n "$strict" ] || { echo "server $n makes no machine"; exit 2; }
begun=$(inside "$usual")
sleep 6
check 'both machines are kept, and no other word is there of them' '0 yes 1 0' \
  "$(status before) $(says before '^this server keeps machines: 2 now$') $(says before 'the machine ')"
on "mv /keep/machines/$usual /keep/aside"
check 'planted: what is kept of one is gone, and raise status names it' '0 yes, except 1 machine 1' \
  "$(status gone) $(says gone "^NOT PROTECTED: the machine $usual: .*no machine is kept in ")"
on "mv /keep/aside /keep/machines/$usual"
check 'with it back all is well' '0 yes' "$(status back)"
# Without the worker, which would begin such a machine anew. The new name is on the same file system, or it would be a new file.
on 'systemctl stop virtax-worker; mkdir /run/aside; mv /run/virtax/vmm/*.sock /run/aside'
# One has nothing at its name, one a file, and one a socket at which nobody listens. Some of the monitors have no machine yet.
# shellcheck disable=SC2016 # it runs over there
on 'cd /run/virtax/vmm; set -- /run/aside/*; : > "${1##*/}"
  python3 -I -c "import socket, sys; socket.socket(socket.AF_UNIX).bind(sys.argv[1])" "${2##*/}"'
unknown='yes, but whether each machine is protected is not known'
of() { sed -n "s/^NOT KNOWN: whether virtax's monitor with the process \([0-9]*\) has a machine that a crash would end: $2.*/\1/p" "$out/$1.txt" | sort | xargs; }
check 'planted: nobody listens where the monitors should, and that is no plain yes' "0 $unknown" "$(status unheard)"
check 'each of them is named by its process' "$(on 'pgrep -x virtax-vmm' | sort | xargs)" "$(of unheard 'it cannot be asked at ')"
check 'and none is called a machine' 0 "$(says unheard 'the machine ')"
on 'mv /run/aside/* /run/virtax/vmm; rmdir /run/aside; systemctl start virtax-worker'
check 'with them back all is well' '0 yes' "$(status heard)"
on 'mkdir /run/other; systemd-run --quiet --unit other /usr/local/bin/virtax-vmm --orders /run/other/vmm.other.sock; sleep 2'
other=$(on 'systemctl show --property MainPID --value other')
check 'a monitor in another folder is asked as well' '0 yes' "$(status other)"
on "kill -STOP $other"
check 'planted: that one gives no answer, and is named' "0 $unknown $other" "$(status mute) $(of mute 'it gives no answer in ')"
on "kill -CONT $other; systemctl stop other; rm -r /run/other"
# Any user can give a program the name and the words of a monitor, and listen there.
# shellcheck disable=SC2016 # it runs over there
on 'install -d -o nobody /var/tmp/theirs; cp /usr/bin/python3 /var/tmp/theirs/virtax-vmm
  for how in mute nonsense; do systemd-run --quiet --uid nobody --unit "$how" /var/tmp/theirs/virtax-vmm -I -c "import socket, sys, time
here = socket.socket(socket.AF_UNIX)
here.bind(sys.argv[2])
here.listen()
while True:
  other, _ = here.accept()
  other.sendall(b\"\\x1b[2Jnonsense\") if sys.argv[3] == \"nonsense\" else time.sleep(1000)" --orders "/var/tmp/theirs/$how.sock" "$how"; done; sleep 1'
check 'planted: two programs of another user look like monitors' 2 "$(on 'pgrep -u nobody -cx virtax-vmm')"
check 'and nobody hears of them' '0 yes 0' "$(status theirs) $(says theirs '^NOT ')"
on 'systemctl stop mute nonsense; rm -r /var/tmp/theirs'

echo '== PLANTED: the start of the kept disk is lost'
zeros='dd if=/dev/zero of=/dev/pmem0 bs=4096 count=1 conv=notrunc,fsync status=none'
on "$zeros; $zeros seek=32768"
ends b
lost=$(disk)
until_true 240 runs "$usual"
check 'the usual machine runs, begun anew from its disk' yes "$(now=$(inside "$usual"); [ -z "$now" ] || [ "$now" = "$begun" ] || echo yes)"
check 'on ordinary memory' 'ordinary-memory tmpfs' "$(on 'findmnt -no SOURCE,FSTYPE /keep' | xargs)"
sleep 6
said=$(status refused)
check 'raise status says why no crash is survived' '1 no 1' "$said $(says refused '^NOT PROTECTED: the kept disk /dev/pmem0 was refused because it is damaged: its start is gone')"
check 'and names the machine' 1 "$(says refused "^NOT PROTECTED: the machine $usual: ")"
check 'the machine itself says it too' 1 "$(waits "$usual" | tee "$out/usual.txt" | grep -c 'not protected: ')"
check 'the strict one does not run' no "$(runs "$strict" && echo yes || echo no)"
# The end of the server took it, and nobody but a person may give up what was in its memory.
check 'and says why' 1 "$(waits "$strict" | tee "$out/strict.txt" | grep -c 'label recovery=strict, so it is not started from its disks by itself')"
check 'no second Linux is loaded' 0 "$(on 'cat /sys/kernel/kexec_crash_loaded')"
begun=$(inside "$usual")
ends c
check 'a crash in that state ends in a usual start' 0 "$(on 'grep -c raise.boot= /proc/cmdline')"
until_true 240 runs "$usual"
check 'the machine is another start again: nothing of an earlier one came back' yes "$(now=$(inside "$usual"); [ -z "$now" ] || [ "$now" = "$begun" ] || echo yes)"
check 'and all of the refused disk is as it was' "$lost" "$(disk)"

echo '== PLANTED: the ordinary memory is full'
begun=$(inside "$usual")
on 'dd if=/dev/zero of=/keep/full bs=1M status=none; df -k /keep | tail -1'
begin=$SECONDS
more=$(make '' 2> "$out/more.txt")
sleep 20
echo "to ask for a further machine took $((SECONDS - begin - 20)) s: ${more:-refused}"
[ -z "$more" ] || waits "$more" >> "$out/more.txt"
cat "$out/more.txt"
check 'a further machine is refused by name, or says what it lacks' yes "$(grep -qiE 'space|full|memory|not protected' "$out/more.txt" && echo yes)"
check 'the one that runs goes on' "$begun" "$(inside "$usual")"
on 'rm /keep/full'
if [ -n "$more" ]; then
  until_true 120 runs "$more"
  check 'and with room again the other one runs too' yes "$(runs "$more" && echo yes)"
fi

echo '== a person throws the refused disk away'
on 'bash /usr/lib/raise/keep.sh new'
was=$(boot)
on 'systemctl reboot' > /dev/null 2>&1
another() { local now; now=$(boot); [ -n "$now" ] && [ "$now" != "$was" ]; }
until_true 240 another
until_true 240 runs "$usual"
until_true 180 is_protected
on "vx machine stop $strict --wait; vx machine start $strict"
until_true 120 runs "$strict"
sleep 6
check 'both machines run and are kept' "0 yes yes yes" "$(status after) $(runs "$usual" && echo yes) $(runs "$strict" && echo yes)"
check 'no service failed' none "$(on 'systemctl --failed --plain --no-legend; echo none' | cut -d' ' -f1 | xargs)"
cat "$out/after.txt"
echo "$passed right, $bad failed"
[ "$bad" = 0 ]
