#!/usr/bin/env bash
# A rented server in the place of a virtual one: what tests/rounds/run.py --rig metal needs of it. This program runs on
# another server, and there lies what the crashed one said last.
#   server.sh show <n>               which server it is and which one listens, one name=value on each line
#   server.sh ssh <n> <command>      runs it there as root
#   server.sh console <n>            all it said on its console, --size for the length, --from <byte> for the rest
#   server.sh crash <n> --restart <seconds>   a real panic of its Linux, with its hardware watchdog running before it.
#                                    <seconds> after a panic that starts no second Linux it starts anew
#                                    With AYW_TOGETHER=<folder>:<number> it waits before that until so many servers are
#                                    ready for theirs: then they crash at the same time. Not longer than PATIENCE seconds (60)
#   server.sh faults <n>             ends with 3 and names them if its console has errors of the hardware. A server that
#                                    nobody hears because it never crashes has none to tell of
#   server.sh wait <n>               until its next Linux can be logged in to, and stops the watchdog there
#
# $AYW_STATE/metal-<n> is a folder that only this user may read, with
#   ssh.conf       how ssh reaches it: one host with the name "server", its address, user and key
#   known_hosts    its host key alone, which has to be the same after the crash
#   console.txt    its console, written by a program that runs all the time and only adds to it: hear.py for the serial
#                  console that a provider gives, or listen.py for what wire/ sends
#   lock           an empty file
#   restarts       one line for each usual restart of the server, which server.sh ssh writes before the order goes out.
#                  A new AYW_STATE for the same server takes this file along
# WATCHDOG is the time in seconds that a crash has until the watchdog starts the server anew (600). KERNEL is the kernel that
# the plan names: a crash begins only on that one. RESTARTS is how many usual restarts of each server the plan allows in all.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
die() { echo "$1" >&2; exit 1; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/server.sh" >&2; exit 2; }
[ $# -ge 2 ] || usage
what=$1 n=$2
shift 2
[[ $n =~ ^[1-9][0-9]?$ ]] || usage
dir=${AYW_STATE:?a folder that is only for this}/metal-$n
if [ -L "$dir" ] || [ ! -d "$dir" ] || [ ! -O "$dir" ] || [ "$(stat -c %a "$dir")" != 700 ]; then
  die "$dir is not a folder that only this user may read"
fi

# A login of its own each time, and only at the server with this key.
login=(-F "$dir/ssh.conf" -o BatchMode=yes -o ConnectTimeout=5 -o ControlPath=none -o StrictHostKeyChecking=yes
  -o UserKnownHostsFile="$dir/known_hosts" -o GlobalKnownHostsFile=/dev/null)
on() { ssh "${login[@]}" -o LogLevel=ERROR server "$@"; }
# The dying Linux still takes a login for a moment after its panic is on the console. The program at this end then waits for
# an answer without an end: its own time limit counts only until the server has said who it is.
answers() { timeout 10 ssh "${login[@]}" -o LogLevel=ERROR server true 2> /dev/null; }
now() { python3 -I -c 'import time; print(time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW))'; }
size() { stat -c %s "$dir/console.txt"; }
from() { tail -c "+$(($1 + 1))" "$dir/console.txt" | tr -d '\r'; }

show() {
  local way
  # shellcheck disable=SC2016 # it is a name on the other side
  way=$(on 'echo "$SSH_CONNECTION"') || die 'no login'
  echo "folder=$dir"
  echo "address=$(cut -d' ' -f3 <<< "$way")"
  echo "host_key=$(awk 'NF == 3 && !/^#/ { print $2, $3 }' "$dir/known_hosts")"
  echo "listener_address=$(cut -d' ' -f1 <<< "$way")"
  echo "listener_key=$(cut -d' ' -f1,2 /etc/ssh/ssh_host_ed25519_key.pub)"
  echo "listener_boot=$(cat /proc/sys/kernel/random/boot_id)"
  # The secret key that logs in: the runner looks through all it wrote that no part of it is in there.
  echo "login_file=$(ssh -G -F "$dir/ssh.conf" server | sed -n 's/^identityfile //p' | head -n 1)"
}

# What of the automatic updates runs there, and its kernel. The [/] keeps pgrep from finding the shell that asks.
# shellcheck disable=SC2016 # read by the server
updates='for p in dpkg apt apt-get; do pgrep -x "$p" > /dev/null && echo "busy: $p runs"; done
pgrep -f "[/]usr/bin/unattended-upgrade" > /dev/null && echo "busy: unattended-upgrades runs"
systemctl is-active --quiet apt-daily-upgrade.service && echo "busy: apt-daily-upgrade.service is active"
echo "kernel: $(uname -r)"'

# On 28 December 2026 the automatic updates of a rented server restarted its sshd until systemd gave up, and an update may
# bring a kernel that the next start boots. A crash waits for neither of them: then it does not begin.
calm() {
  local said busy running
  [ -n "${KERNEL:-}" ] || die 'KERNEL does not name the kernel of the plan. NOTHING WAS CRASHED'
  said=$(on "$updates") || die 'no login'
  busy=$(sed -n 's/^busy: //p' <<< "$said" | paste -sd, - | sed 's/,/, /g')
  [ -z "$busy" ] || die "$busy: NOTHING WAS CRASHED"
  running=$(sed -n 's/^kernel: //p' <<< "$said")
  [ "$running" = "$KERNEL" ] || die "it runs the kernel $running, and the plan names $KERNEL. NOTHING WAS CRASHED"
}

together() { # the last thing before a crash, when more than one server crashes
  local folder=${AYW_TOGETHER%:*} all=${AYW_TOGETHER##*:} end=$((SECONDS + ${PATIENCE:-60}))
  : > "$folder/ready-$n"
  until [ "$(find "$folder" -name 'ready-*' | wc -l)" = "$all" ]; do
    [ "$SECONDS" -lt "$end" ] || {
      # ignored: the next line says that nothing was crashed, and the watchdog says for itself what is wrong
      on 'python3 -I - off' < "$here/watchdog.py" >&2 || true
      die 'the others are not ready. NOTHING WAS CRASHED'
    }
    sleep 0.02
  done
}

faults() {
  local found
  [ -e "$dir/console.txt" ] || return 0
  found=$(tr -d '\r' < "$dir/console.txt" | { grep -aE 'mce: \[Hardware Error\]|NVMe.*(I/O error|critical)|Uncorrected' || [ $? = 1 ]; }) ||
    die 'its console could not be read'
  [ -n "$found" ] || return 0
  echo "$found"
  return 3
}

crash() {
  local boot start at end line mark
  { [ $# = 2 ] && [ "$1" = --restart ]; } || usage
  # Is this the console of that server, and does it still speak? Without it a crash proves nothing.
  mark="as-you-were heard $(python3 -I -c 'import secrets; print(secrets.token_hex(16))')"
  start=$(size)
  on "echo '<1>$mark' > /dev/kmsg" || die 'no login'
  end=$((SECONDS + 10))
  until grep -aqF "$mark" <(from "$start"); do
    [ "$SECONDS" -lt "$end" ] || die 'its console is not heard here. NOTHING WAS CRASHED'
    sleep 0.1
  done
  calm
  # Without its driver. With it the loader hands the driver on to the second Linux, which stops the watchdog when it loads
  # that, and a comeback that hangs would stand there for good.
  on "python3 -I - restart ${WATCHDOG:-600}" < "$here/watchdog.py" >&2 || die 'no watchdog runs there. NOTHING WAS CRASHED'
  # Nothing that restarts follows a step that failed: the watchdog that runs now would start the server again.
  boot=$(on "sysctl -qw kernel.panic=$2; cat /proc/sys/kernel/random/boot_id") || {
    on 'python3 -I - off' < "$here/watchdog.py" >&2 ||
      die "the login that sets kernel.panic failed, and so did the one that stops its watchdog: that may start it again within ${WATCHDOG:-600} s. NOTHING WAS CRASHED"
    die 'the login that sets kernel.panic failed, and its watchdog is off. NOTHING WAS CRASHED'
  }
  [ -z "${AYW_TOGETHER:-}" ] || together
  start=$(size)
  at=$(now)
  # The login never ends in order: its server is gone. A slow line needs seconds until the order is there, so it is cut
  # when nobody waits for the panic any more.
  timeout 20 ssh "${login[@]}" -o LogLevel=QUIET server 'echo c > /proc/sysrq-trigger' > /dev/null 2>&1 < /dev/null &
  end=$((SECONDS + 20))
  until line=$(grep -am1 'Kernel panic' <(from "$start")); do
    [ "$SECONDS" -lt "$end" ] || die 'no panic on its console after 20 s'
    sleep 0.05
  done
  [[ $line == *'Kernel panic - not syncing: sysrq triggered crash'* ]] ||
    die "it panicked by itself, before the planted crash: $line"
  # Times are CLOCK_MONOTONIC_RAW of this computer in nanoseconds.
  printf 'planted=sysrq\nasked_ns=%s\nconsole_from=%s\nboot_before=%s\npanic=%s\n' "$at" "$start" "$boot" "$line"
}

wait_for() {
  local end=$((SECONDS + ${WATCHDOG:-600} + 300))
  until answers; do
    [ "$SECONDS" -lt "$end" ] || die 'it does not come back'
    sleep 0.2
  done
  on 'python3 -I - off' < "$here/watchdog.py" >&2 || die 'its watchdog still runs, and would start it anew'
}

# A usual restart (systemctl reboot, or the first start by start.sh) is counted before its order goes out. One more than
# RESTARTS is not done, and nor is the watchdog set that comes before one: the run stops there.
counted() { # counted <the order>
  local made=0 what=restart
  case $1 in
    *'systemctl reboot'* | *'/usr/lib/raise/start.sh'*) ;;
    *'python3 -I - restart '*) what=watchdog ;;
    *) return 0 ;;
  esac
  [[ ${RESTARTS:-} =~ ^[0-9]+$ ]] ||
    die 'RESTARTS does not say how many usual restarts of a server the plan allows. It was not started again'
  [ ! -s "$dir/restarts" ] || made=$(grep -c . "$dir/restarts")
  [ "$made" -lt "$RESTARTS" ] ||
    die "it is not started again: that would be its usual restart number $((made + 1)), and RESTARTS allows $RESTARTS. The run stops here, and what is left of it is not played"
  [ "$what" = watchdog ] || echo "$(date -u +%FT%TZ) ${1:0:80}" >> "$dir/restarts"
}

case $what in
  show) show ;;
  ssh) counted "$*"; on "$@" ;;
  crash) crash "$@" ;;
  faults) faults ;;
  wait) wait_for ;;
  console)
    case ${1:-} in
      '') cat "$dir/console.txt" ;;
      --size) size ;;
      --from) tail -c "+$(($2 + 1))" "$dir/console.txt" ;;
      *) usage ;;
    esac
    ;;
  *) usage ;;
esac
