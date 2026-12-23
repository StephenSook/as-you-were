#!/usr/bin/env bash
# Shows that server.sh does what its help says, on a server without virtax, in a state folder of its own. About a minute.
#
#   servertest.sh [<n>]     the number that the server gets (9); AYW_NET and AYW_CACHE as for server.sh
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
n=${1:-9}
dir=$(mktemp -d)
export AYW_STATE=$dir/state
server() { bash "$here/server.sh" "$@"; }
trap 'server forget "$n" 2> /dev/null || true; rm -r -- "$dir"' EXIT
# shellcheck source=/dev/null
. "$here/checks.sh"
field() { server show "$n" | sed -n "s/^$1=//p"; }
boot() { server ssh "$n" cat /proc/sys/kernel/random/boot_id; }
linuxes() { server console "$n" --from "$1" | grep -ac 'Linux version'; }

with=(--virtax none --mem 3072 --append 'crashkernel=640M ayw_mark=1')
takes 'a new server' server up "$n" "${with[@]}"
says 'Linux 7.0' 7.0.0-56-generic server ssh "$n" uname -r
says 'the added kernel argument' ayw_mark=1 server ssh "$n" grep -o ayw_mark=1 /proc/cmdline
says 'the exit code of a command in it goes through' 7 bash -c "bash '$here/server.sh' ssh $n 'exit 7'; echo \$?"

# One that runs is never changed in silence.
pid=$(field pid)
takes 'up once more with the same options' server up "$n" "${with[@]}"
stops 'up with other options on one that runs' 'down first' server up "$n" --virtax none --mem 2048
stops 'up with --fresh on one that runs' 'down first' server up "$n" "${with[@]}" --fresh
says 'the same process still runs' "$pid" field pid

# An orderly end, then another disk is asked for: the old one has to stay until somebody says --fresh.
server ssh "$n" 'echo kept > /root/note'
takes 'an orderly end' server down "$n"
if [ "$(server console "$n" | grep -ac 'reboot: Power down')" -ge 1 ]; then ok 'its Linux shut down by itself'; else no 'no orderly end on the console'; fi
stops 'up with virtax on a disk without it' '--fresh' server up "$n" --virtax release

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
said=$(server crash "$n" 2>&1) || true
from=$(sed -n 's/^console_from=//p' <<< "$said")
if grep -q '^panic=.*Kernel panic - not syncing: sysrq' <<< "$said"; then ok 'a real panic'; else no "no panic: $said"; fi
takes 'it can be logged in to again' server wait "$n"
says 'a second Linux runs' ayw_second=1 server ssh "$n" grep -o ayw_second=1 /proc/cmdline
if [ "$(boot)" != "$first" ]; then ok 'with a boot id of its own'; else no 'the same boot id'; fi
says 'without a restart of the virtual computer' "$pid" field pid
says 'the console after the crash holds one more Linux' 1 linuxes "${from:-0}"

# With none in memory it stays dead, and nothing here changes that.
second=$(server console "$n" --size)
said=$(server crash "$n" --by nmi 2>&1) || true
if grep -q '^panic=.*Kernel panic - not syncing: NMI' <<< "$said"; then ok 'a panic by an interrupt from outside'; else no "no panic: $said"; fi
sleep 10
says 'it stays dead' 0 linuxes "$second"
stops 'and does not answer' '' timeout 8 bash "$here/server.sh" ssh "$n" true
says 'its process is still there to be looked at' "$pid" field pid

bridge=$(field bridge) name=$(field folder)
takes 'forget' server forget "$n"
if [ ! -e "$name" ] && ! ip link show "${name##*/}" > /dev/null 2>&1; then ok 'nothing of it is left'; else no "something of $name or $bridge is left"; fi
finish servertest 28
