#!/usr/bin/env bash
# Shows that server.sh does what its help says, in a state folder of its own. A minute without virtax; with <dir>, an own
# build that holds at least virtax-vmm and the package of the module, also what virtax-install up does with it: 3 more.
#
#   servertest.sh [<n> [<dir>]]     the number that the server gets (9); AYW_NET and AYW_CACHE as for server.sh
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
bad=0 n=${1:-9} build=${2:-} least=71
dir=$(mktemp -d)
# Not from the root on: that has to work too.
cd "$dir"
export AYW_STATE=state
server() { bash "$here/server.sh" "$@"; }
leave() { # with a fault, what the server said last is kept
  # Stopped from outside, one of its commands may still run and have the server. The folder is the way to it, so it stays then.
  if [ "$bad" = 0 ] && server forget "$n"; then
    rm -r -- "$dir"
  else
    server down "$n" --hard || echo "server $n still runs: AYW_STATE=$dir/state bash $here/server.sh forget $n"
    echo "to look at: $dir"
  fi
}
trap leave EXIT
# shellcheck source=/dev/null
. "$here/checks.sh"
field() { server show "$n" | sed -n "s/^$1=//p"; }
admin() { if [ "$(id -u)" = 0 ]; then "$@"; else sudo "$@"; fi; }
there() { if ip link show "$1" > /dev/null 2>&1; then echo yes; else echo no; fi; }
boot() { server ssh "$n" cat /proc/sys/kernel/random/boot_id; }
linuxes() { # grep ends with 1 when there is none, which is an answer too
  local said
  said=$(server console "$n" --from "$1") || return
  grep -ac 'Linux version' <<< "$said" || [ $? = 1 ]
}

# Two servers at once in a new folder, twenty times: they stop at the cache, after the key was made.
hung=0 keys=0
for i in $(seq 20); do
  for who in 1 2; do
    AYW_STATE=$dir/keys/$i AYW_CACHE=/usr timeout 10 bash "$here/server.sh" up "$who" > /dev/null 2>&1 < <(sleep 10) &
    pids[who]=$!
  done
  for who in 1 2; do
    code=0; wait "${pids[who]}" || code=$?
    [ "$code" != 124 ] || hung=$((hung + 1))
  done
  [ ! -s "$dir/keys/$i/key.pub" ] || keys=$((keys + 1))
done
says 'two at once in a new folder: none hangs, one key each time' '0 20' echo "$hung $keys"

# An installation that fails is not taken for a server the next time.
mkdir "$dir/broken"
printf '#!/bin/sh\necho planted >&2\nexit 1\n' > "$dir/broken/virtax-install"
stops 'an installation that fails' 'the installation failed' server up "$n" --virtax "$dir/broken"
says 'its unfinished server does not run on' '' field pid
stops 'the same once more' 'the installation failed' server up "$n" --virtax "$dir/broken"
server forget "$n"

# Cables and bridges of others: neither used nor taken away.
other=$((n % 99 + 1)) net=${AYW_NET:-88}
admin ip tuntap add dev "ayw$net-$other" mode tap
stops 'a cable that somebody else made is not taken' 'belongs to somebody else' server up "$other" --virtax none
server down "$other" || true
says 'and not taken away' yes there "ayw$net-$other"
admin ip link delete "ayw$net-$other" 2> /dev/null || true
admin ip link add ayw251 type bridge
AYW_NET=251 stops 'a bridge that somebody else made is not taken' 'not one of ours' server up "$other" --virtax none
AYW_NET=251 server down "$other" || true
says 'and not taken away' yes there ayw251
admin ip address add 192.168.251.1/24 dev ayw251
AYW_NET=251 stops 'also when it has the address that ours would have' 'not one of ours' server up "$other" --virtax none
AYW_NET=251 server down "$other" || true
admin ip link delete ayw251 2> /dev/null || true

# Ctrl+C at a keyboard goes to all programs of the command, in the middle of the start.
interrupted() {
  python3 -I - "$here/server.sh" "$dir/state/ayw$net-$n/qemu.pid" "$n" << 'PY'
import os, signal, subprocess, sys, time
p = subprocess.Popen(["bash", sys.argv[1], "up", sys.argv[3], "--virtax", "none"], start_new_session=True,
                     stderr=subprocess.DEVNULL, preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
for _ in range(600):
    if os.path.exists(sys.argv[2]):
        break
    time.sleep(0.1)
time.sleep(1)
os.killpg(p.pid, signal.SIGINT)
print("ended with an error" if p.wait(60) else "went on")
PY
}
says 'Ctrl+C in the middle of a start' 'ended with an error' interrupted
says 'leaves no server' '' field pid
says 'and no cable' no there "ayw$net-$n"
ln -s "$dir/state" "$dir/link"
stops 'a folder for the servers that is a link' 'is a link' env AYW_STATE="$dir/link" bash "$here/server.sh" forget "$n"
if [ -d "$dir/state/ayw$net-$n" ]; then ok 'nothing was deleted through it'; else no 'deleted through the link'; fi
server forget "$n"

with=(--virtax none --mem 3072 --add kdump-tools --append 'crashkernel=640M ayw_mark=1')
# As after a power cut: one half of each key is there. And a session: until it ends nobody else touches this server, and
# the server that was started in it does not keep the session open.
mkdir -p "$dir/state/ayw$net-$n"
chmod 700 "$dir/state/ayw$net-$n"
rm -- "$dir/state/key.pub"
echo 'half a key' > "$dir/state/ayw$net-$n/ssh_host_ed25519_key"
takes 'a new server, after a start that broke off between the halves of its keys' \
  server session "$n" bash "$here/server.sh" up "$n" "${with[@]}"
says 'Linux 7.0' 7.0.0-56-generic server ssh "$n" uname -r
says 'no shadow stacks in it' 0 server ssh "$n" 'grep -c user_shstk /proc/cpuinfo || [ $? = 1 ]'
# One program that asks for one, on processor 1. There, all the others have to live on.
ask='import ctypes; print(ctypes.CDLL(None).syscall(158, 0x5001, 1))'
says 'a program that asks for a shadow stack gets none' -1 server ssh "$n" "taskset -c 1 python3 -I -c '$ask'"
# shellcheck disable=SC2016 # the server puts these in
says 'and no other program dies of it' 0 server ssh "$n" 'bad=0; for _ in $(seq 50); do taskset -c 1 true || bad=$((bad + 1)); done; echo $bad'
takes 'nothing of that kind on its console' server faults "$n"
seen=$(server console "$n" --size)
server ssh "$n" "python3 -I -c 'import ctypes; ctypes.string_at(0)'" > /dev/null 2>&1 || true
says 'but the end of a common program is there' 1 bash -c "bash '$here/server.sh' console $n --from $seen | grep -ac 'python3.*segfault at 0 .* error 4 '"
takes 'which is no fault of the computer' server faults "$n"
says 'the added kernel argument' ayw_mark=1 server ssh "$n" grep -o ayw_mark=1 /proc/cmdline
says 'the added package' 'install ok installed' server ssh "$n" "dpkg-query -W -f '\${Status}' kdump-tools"
says 'the added argument counts, not the one of that package' $((640 << 20)) server ssh "$n" cat /sys/kernel/kexec_crash_size
# It would load a second Linux of its own.
server ssh "$n" 'systemctl -q disable --now kdump-tools; kexec -p -u'
says 'the exit code of a command in it goes through, at once and without a word' 7 bash -c "timeout 15 bash '$here/server.sh' ssh $n 'exit 7'; echo \$?"

# One that runs is never changed in silence.
pid=$(field pid)
# shellcheck disable=SC2016 # awk's own fields
says 'it may open as many files as the user may' yes awk '/^Max open files/ {print $4 == $5 ? "yes" : "no: " $4}' "/proc/$pid/limits"
server session "$n" sleep 5 &
sleep 0.5
stops 'down in the session of somebody else' 'in use (process [0-9]*, since' server down "$n"
stops 'forget in the session of somebody else' 'in use' server forget "$n"
stops 'a crash in the session of somebody else' 'in use' server crash "$n"
stops 'a session in the session of somebody else' 'in use' server session "$n" true
wait $!
says 'none of them touched it' "$pid" field pid
takes 'up once more with the same options' server up "$n" "${with[@]}"
stops 'up with other options on one that runs' 'down first' server up "$n" --virtax none --mem 2048
stops 'up with --fresh on one that runs' 'down first' server up "$n" "${with[@]}" --fresh
says 'the same process still runs' "$pid" field pid

# Somebody types a name at the login prompt, somebody else looks on.
timeout 5 bash "$here/server.sh" console "$n" --from "$(server console "$n" --size)" --follow > "$dir/seen.txt" &
looks=$!
sleep 1
long=ayw-typed-by-a-test
takes 'a line typed into the console' server console "$n" --send "$long"
wait "$looks" || true
if grep -aqF "$long" "$dir/seen.txt" && grep -aq 'Password:' "$dir/seen.txt"; then ok 'its answer is seen by who follows the console'; else no "seen: $(tail -2 "$dir/seen.txt")"; fi

# Somebody else has a server of the same number, in a folder of their own. Their down is not ours.
AYW_STATE=$dir/else server down "$n" || true
takes 'the down of somebody else does not cut our cable' server ssh "$n" true

# An orderly end, then another disk is asked for: the old one has to stay until somebody says --fresh.
server ssh "$n" 'echo kept > /root/note'
takes 'an orderly end' server down "$n"
if [ "$(server console "$n" | grep -ac 'reboot: Power down')" -ge 1 ]; then ok 'its Linux shut down by itself'; else no 'no orderly end on the console'; fi
stops 'up with virtax on a disk without it' '--fresh' server up "$n" --virtax release

# The disk that was installed once lies under the server's own disk. One other byte in it, and nothing starts from it.
laid=$(cat "$dir/state/ayw$net-$n/disk.from")
middle=$(($(stat -c %s "$laid") / 2))
byte=$(od -An -tu1 -j "$middle" -N 1 "$laid")
put() { python3 -I -c 'import sys; f = open(sys.argv[1], "r+b"); f.seek(int(sys.argv[2])); f.write(bytes([int(sys.argv[3])]))' "$laid" "$middle" "$1"; }
put $((byte ^ 1))
stops 'one byte changed in the installed disk' 'not as it was made' server up "$n" "${with[@]}"
put "$byte"
mv "$laid.sha256" "$dir/kept.sha256"
stops 'an installed disk of which nothing says how it was made' 'has no checksum beside it, as when an older version' server up "$n" "${with[@]}"
mv "$dir/kept.sha256" "$laid.sha256"
mv "$laid" "$dir/kept.disk"
stops 'no installed disk under the disk of the server' 'not there any more' server up "$n" "${with[@]}"
mv "$dir/kept.disk" "$laid"

# Files that are laid over / before the system starts, once per set of files.
mkdir -p "$dir/files/etc/ayw" "$dir/files/usr/local/bin"
echo one > "$dir/files/etc/ayw/note"
printf '#!/bin/sh\necho it runs\n' > "$dir/files/usr/local/bin/ayw-note"
chmod 755 "$dir/files/usr/local/bin/ayw-note"
takes 'up with files' server up "$n" "${with[@]}" --files "$dir/files"
says 'the disk was kept' kept server ssh "$n" cat /root/note
says 'a file is there' one server ssh "$n" cat /etc/ayw/note
says 'a program is there and runs' 'it runs' server ssh "$n" ayw-note
# shellcheck disable=SC2016 # the server puts these in
says 'they belong to root' 'root:644 root:755' server ssh "$n" 'echo $(stat -c %U:%a /etc/ayw/note /usr/local/bin/ayw-note)'

# A real panic. A second Linux that waits in memory takes over, and both are on the one console.
# shellcheck disable=SC2016 # the server puts these in
server ssh "$n" 'k=$(uname -r)
  kexec -s -p "/boot/vmlinuz-$k" --initrd="/boot/initrd.img-$k" \
    --command-line="$(sed -E "s/crashkernel=[^ ]*//" /proc/cmdline) nr_cpus=1 reset_devices ayw_second=1"'
first=$(boot) pid=$(field pid)
# On a computer with much else to do a login takes seconds. The order has to come through all the same.
mkdir "$dir/slow"
printf '#!/bin/sh\nsleep 3\nexec %s "$@"\n' "$(command -v ssh)" > "$dir/slow/ssh"
chmod 755 "$dir/slow/ssh"
said=$(PATH=$dir/slow:$PATH server crash "$n" 2>&1) || true
from=$(sed -n 's/^console_from=//p' <<< "$said")
if grep -q '^panic=.*Kernel panic - not syncing: sysrq' <<< "$said"; then ok 'a real panic'; else no "no panic: $said"; fi
takes 'it can be logged in to again' server wait "$n"
says 'a second Linux runs' ayw_second=1 server ssh "$n" grep -o ayw_second=1 /proc/cmdline
if [ "$(boot)" != "$first" ]; then ok 'with a boot id of its own'; else no 'the same boot id'; fi
says 'without a restart of the virtual computer' "$pid" field pid
says 'the console after the crash holds one more Linux' 1 linuxes "${from:-0}"

# With none in memory it stays dead, and nothing here changes that.
second=$(server console "$n" --size)
# No login works any more, as in a server that hangs: the interrupt has to do without.
server ssh "$n" 'systemctl stop ssh.socket ssh.service' || true
stops 'a server without a login' 'refused' server ssh "$n" true
said=$(server crash "$n" --by nmi 2>&1) || true
if grep -q '^panic=.*Kernel panic - not syncing: NMI' <<< "$said"; then ok 'a panic by an interrupt from outside'; else no "no panic: $said"; fi
sleep 10
says 'it stays dead' 0 linuxes "$second"
stops 'and does not answer' 'timed out' timeout 8 bash "$here/server.sh" ssh "$n" true
says 'its process is still there to be looked at' "$pid" field pid

bridge=$(field bridge) name=$(field folder)
# The bridge goes with the last server on it. Meanwhile no other one may put its cable there.
says 'the network is changed by one at a time' 124 bash -c "flock /sys/class/net timeout 3 bash '$here/server.sh' down $other; echo \$?"
# Whoever starts a server or changes it has its lock. Meanwhile it is not stopped and not deleted.
flock "$name/lock" sleep 14 &
sleep 0.3
stops 'down while somebody starts it' 'right now' server down "$n" --hard
stops 'forget while somebody starts it' 'right now' server forget "$n"
says 'it is still there' "$pid" field pid
wait $!
server down "$n" --hard
put $((byte ^ 1))
# shellcheck disable=SC2154 # checks.sh sets it
so_far=$missed
takes 'one byte changed in the installed disk, with --fresh: it is made again' server up "$n" "${with[@]}" --fresh
if [ "$missed" = "$so_far" ]; then
  takes 'and is whole' bash -c "sha256sum --check --quiet '$laid.sha256' < '$laid'"
  # The same again, and this time the start breaks off before the new installation is there.
  server down "$n" --hard
  rm -- "$laid.sha256"
  mkdir "$dir/planted"
  # shellcheck disable=SC2016 # the planted program puts these in
  printf '#!/bin/sh\n[ "$1" != create ] || { echo planted >&2; exit 1; }\nexec %s "$@"\n' "$(command -v qemu-img)" > "$dir/planted/qemu-img"
  chmod 755 "$dir/planted/qemu-img"
  stops 'a start with --fresh that breaks off' planted env PATH="$dir/planted:$PATH" bash "$here/server.sh" up "$n" "${with[@]}" --fresh
  says 'leaves no old disk that the next one would lay over a new installation' no bash -c "[ ! -e '$name/disk.qcow2' ] && echo no"
else
  for what in 'and is whole' 'a start with --fresh that breaks off' 'leaves no old disk'; do unreached "$what: it was not made"; done
fi
takes 'forget' server forget "$n"
if [ ! -e "$name" ] && ! ip link show "${name##*/}" > /dev/null 2>&1; then ok 'nothing of it is left'; else no "something of $name or $bridge is left"; fi

# The control for the shadow stacks: a server as it was before, and the same one program in it.
if grep -qw user_shstk /proc/cpuinfo && [ "$(qemu-system-x86_64 -cpu help | grep -cw shstk)" = 0 ]; then
  least=$((least + 3))
  takes 'a server with shadow stacks by half' server up "$n" --virtax none --mem 1024 --shadow-stacks --cpu host,migratable=off,+invtsc
  printf nousershstk > "$dir/state/ayw$net-$n/shadow"
  stops 'one that should have none, and has them, is refused' 'it has shadow stacks' server wait "$n"
  # Another program has to run on that processor meanwhile, or there is none that it could kill.
  timeout 20 bash "$here/server.sh" ssh "$n" "timeout 6 taskset -c 1 yes > /dev/null & sleep 0.3
    for _ in 1 2 3 4 5; do taskset -c 1 python3 -I -c '$ask'; done; wait" > /dev/null 2>&1 || true
  # Either line can come alone: when init itself is hit before the others, Linux panics at once.
  stops 'one program kills it, and the console says so' 'error [4-7][0-9a-f] \|Attempted to kill init' server faults "$n"
  server forget "$n"
else
  echo 'NOT RUN  the control for shadow stacks: this computer has none, or this QEMU knows them'
fi

if [ -n "$build" ]; then
  least=$((least + 10))
  # All that virtax-install puts on a server, and since when each of its services runs.
  # shellcheck disable=SC2016 # the server puts these in
  virtax() {
    server ssh "$n" 'find /usr/local/bin /etc/virtax /etc/modprobe.d /etc/modules-load.d /etc/systemd/system -type f \( -name "*virtax*" -o -path "*virtax*" \) \
        -exec sha256sum {} + | sort -k 2
      modinfo -F virtax_source virtax_host; cat /sys/module/virtax_host/srcversion; grep -H . /sys/module/kvm*/parameters/*
      systemctl show -p Id,MainPID,ActiveEnterTimestampMonotonic virtax-{control,storage,worker,ingress}.service'
  }
  has() { grep -c "$1" <<< "$2" || true; }
  takes 'a server with virtax as its makers publish it' server up "$n"
  before=$(virtax)
  if [ "$(has bin/virtax-vmm "$before")" = 1 ] && [ "$(has '^MainPID=[1-9]' "$before")" = 4 ]; then
    ok 'four services of virtax run'
  else
    no "not all of virtax is there: $(has '^MainPID=[1-9]' "$before") services"
  fi
  takes 'virtax-install up once more' server virtax "$n" release
  says 'it changed nothing' "$before" virtax
  takes 'virtax-install up with our own build' server virtax "$n" "$build"
  after=$(virtax)
  says 'its vmm is on the server' 1 has "$(sha256sum < "$build/virtax-vmm" | cut -d' ' -f1)  /usr/local/bin/virtax-vmm" "$after"
  source=$(dpkg-deb --fsys-tarfile "$build"/virtax-host-dkms_*_all.deb | tar -xO --wildcards --no-wildcards-match-slash './usr/src/*/source.sha256' | sha256sum | cut -d' ' -f1)
  says 'its module is on the server' 1 has "^$source\$" "$after"
  # shellcheck disable=SC2016 # the server puts these in
  says 'and it is the one that runs' '' server ssh "$n" '[ "$(cat /sys/module/virtax_host/srcversion)" = "$(modinfo -F srcversion virtax_host)" ] || echo another'
  takes 'virtax-install up with our own build once more' server virtax "$n" "$build"
  says 'it changed nothing' "$after" virtax
fi
finish servertest "$least"
