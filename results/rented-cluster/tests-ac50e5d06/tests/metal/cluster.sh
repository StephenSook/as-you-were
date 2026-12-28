# shellcheck shell=bash
# What is another on four rented servers than on the four virtual ones. tests/qemu/cluster.sh reads this in with
# AYW_RIG=metal, in the place of its own functions of the same names; it is not run by itself. docs/METAL-CLUSTER.md has
# the whole order of an hour with rented servers, and practice.sh tries all of it on virtual ones.
#
# Three servers get the cluster, the fourth has the shared pool, `vx` and the callers and stays up. All four need:
#   - Ubuntu with the same kernel (see image.sh), AMD processors, KVM, and a login as root by a key
#   - a network of their own between them, in which each may use a second address. A provider that lets only the address
#     through that it gave out itself is not enough: virtax wants one address for a control node and one for the worker
#   - a second way in that does not go over that network: virtax puts a program onto its card
#
# $AYW_STATE has beside the folders metal-60 to metal-63 (see server.sh) a file cluster.txt with one line for each:
#   60 <address> <address of its control node> [<way in>]   the same for 61 and 62, without a way in
#   63 <address>
#   me <address> [<address here>]                   where they reach this program, which runs on the fourth server or on a
#                                                   computer that they all reach, and what it listens at, if that differs
# The addresses are those of the network between them, and the names in the known_hosts are the same addresses: the helper
# logs in by them. When this program runs outside that network, a known_hosts line also names the address that ssh.conf has.
# The way in is another address of server 1, for callers outside that network: the machines' ports are on it, and each worker
# sends their traffic out of the card that it uses to reach this program.
# shellcheck disable=SC2034,SC2154 # cluster.sh reads them, and has "here"
server=$here/../metal/server.sh watchdog=$here/../metal/watchdog.py
where() { awk -v n="$1" -v i="$2" '$1 == n { print $i }' "$AYW_STATE/cluster.txt" | grep -E '^[0-9.]+$'; }
at() { where "$1" 2 || die "cluster.txt has no address for $1"; }
control() { where "$(($1 + 59))" 3 || die "cluster.txt has no address for the control node on $(($1 + 59))"; }
there() { srv ssh "$1" true 2> /dev/null; }
only_ours() { :; }

# Each machine also opens a connection to its caller, who runs here, and that one comes from the server that the machine is on.
# Many rented servers let in nothing but logins, and then no round begins. So this is asked before anything is installed.
fresh() {
  local here n
  for n in 61 62; do
    here=$(ip -o route get "$(at "$n")" | sed -n 's/.* src \([0-9.]*\) .*/\1/p')
    knock "$n" "$here" || die "server $n cannot open a connection to $here, where the callers are. Let in there what comes from $(at "$n"), for example: ufw allow from $(at "$n")"
  done
}
knock() { # knock <server> <address here>: whether it can open a connection to that
  python3 -I - "$server" "$@" <<'PY'
import socket, subprocess, sys
server, n, here = sys.argv[1:]
with socket.create_server((here, 0)) as listener:
    listener.settimeout(10)
    knock = f"timeout 8 bash -c 'exec 3<> /dev/tcp/{here}/{listener.getsockname()[1]}'"
    asked = subprocess.Popen([server, "ssh", n, knock], stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        listener.accept()[0].close()
    except TimeoutError:
        sys.exit(1)
    finally:
        asked.wait(timeout=30)
PY
}
known_hosts() {
  local n
  for n in 60 61 62; do
    awk -v a="$(at "$n")" '{ split($1, names, ","); for (i in names) if (names[i] == a) found = 1 } END { exit !found }' \
      "$AYW_STATE/metal-$n/known_hosts" || die "the known_hosts of server $n does not name $(at "$n"), its address in cluster.txt"
  done
  cat "$AYW_STATE"/metal-6[012]/known_hosts
}
way_in() { where 60 4 || at 60; }
# The release crosses no public network: a copy goes to the helper by ssh and is checked there against the list that came by
# ssh too, and the helper serves it at its address in the private network, where the servers fetch it. Nothing listens here.
serve_release() {
  tar -C "$1" -c releases | helper 'set -e; umask 077; rm -rf cluster/served; mkdir -p cluster/served; tar -x -C cluster/served'
  # shellcheck disable=SC2016 # read by the helper
  port=$(helper "bash -s -- $(at 63) $version" <<'SHELL'
set -euo pipefail
cd cluster
(cd "served/releases/$2" && sha256sum --check --quiet --strict ../../../SHA256SUMS.ssh) || { echo 'the copy on the helper is not as its list says' >&2; exit 1; }
[ "$(find "served/releases/$2" -type f | wc -l)" = "$(($(wc -l < SHA256SUMS.ssh) + 1))" ] || { echo 'the copy on the helper has files that its list does not name' >&2; exit 1; }
nohup python3 -I -u -m http.server 0 --bind "$1" --directory served > http.log 2>&1 < /dev/null &
echo "$!" > http.pid
for _ in $(seq 50); do p=$(sed -nE 's/.* port ([0-9]+) .*/\1/p' http.log); [ -z "$p" ] || { echo "$p"; exit 0; }; sleep 0.1; done
exit 1
SHELL
) || die 'the helper cannot serve the verified release'
  release_at=$(at 63)
}
# shellcheck disable=SC2016 # read by the helper # ignored: the web server may have ended by itself
unserve_release() { helper 'cd cluster; if [ -s http.pid ]; then kill "$(cat http.pid)" || true; fi; rm -f http.pid'; }
outside_of() { # the card of this worker toward the callers, who are where cluster.txt says "me": not the helper, which
  local card callers # may serve the release in the meantime (serve_release)
  callers=$(at me)
  card=$(srv ssh "$1" "ip -o route get $callers" | sed -n 's/.* dev \([a-z0-9]*\) .*/\1/p')
  [[ $card =~ ^[a-z0-9]+$ ]] || die "server $1 has no way to $callers"
  echo "$card"
}
# Machines run on servers 2 and 3 alone, so only they need KVM.
worker() { [ "$1" = 61 ] || [ "$1" = 62 ]; }
# Server 4 never crashes, and server 1 neither when it stays up (AYW_STAYS=1, see three.sh). Neither is started again
# between two rounds, and nobody waits for its watchdog. Server 1 may then be the same server as server 4.
stays() { [ "$1" = 63 ] || [ "$1" = "$((59 + ${AYW_STAYS:-0}))" ]; }
release_at=$(at me)
served_at=$(where me 3) || served_at=$release_at

# A server that is not ours to switch off starts again in the normal way, so that a round finds the Linux of its disk and
# all of its memory there. The hardware watchdog runs meanwhile: one that hangs as it goes down starts by itself.
stop_one() {
  local n=$1 before end
  # Nothing that restarts follows a step that failed: after an up that did not end well, what to do is asked first.
  [ -e "$work/up-ended" ] || { echo "server $n is not restarted: the last up did not end well, and what to do is asked first" >&2; return 0; }
  if stays "$n" || ! before=$(srv ssh "$n" 'cat /proc/sys/kernel/random/boot_id' 2> /dev/null); then return 0; fi
  srv ssh "$n" 'python3 -I - restart 900' < "$watchdog" > /dev/null || die "server $n has no watchdog that runs. It was not restarted"
  # ignored: the login ends with the server, and the loop below looks for the next Linux
  srv ssh "$n" 'systemctl reboot' || true
  end=$((SECONDS + 1500))
  until [ "$(srv ssh "$n" 'cat /proc/sys/kernel/random/boot_id' 2> /dev/null || echo "$before")" != "$before" ]; do
    [ "$SECONDS" -lt "$end" ] || die "server $n does not come back"
    sleep 1
  done
  srv wait "$n"
}

# A server gets nothing here that it has already, so that a second call changes nothing.
boot() {
  local n=$1 second='' kvm=''
  [ "$n" = 63 ] || second=$(control "$((n - 59))")
  if worker "$n"; then kvm=kvm; fi
  srv ssh "$n" "bash -s -- $(at "$n") $second $kvm" <<'SHELL' || die "server $n is not fit for it"
set -euo pipefail
no() { echo "$*" >&2; exit 1; }
card=$(ip -o -4 address show to "$1/32" | awk '{print $2}')
[[ $card =~ ^[a-z0-9.]+$ ]] || no 'it has no card with that address'
[[ $(cat /sys/module/kernel/parameters/crash_kexec_post_notifiers) = [N0] ]] || no 'crash_kexec_post_notifiers is on'
# A crash that writes itself into the firmware's store fills it up, and then the server does not start any more.
echo 'blacklist efi_pstore' > /etc/modprobe.d/ayw-no-efi-pstore.conf
! grep -q '^efi_pstore ' /proc/modules || modprobe -r efi_pstore || no 'efi_pstore cannot be taken out'
[ $# -ge 2 ] || exit 0
[ "${3:-}" != kvm ] || [ -w /dev/kvm ] || no 'it has no KVM'
echo 'net.ipv4.conf.all.rp_filter = 2' > /etc/sysctl.d/90-virtax.conf
sysctl -q -p /etc/sysctl.d/90-virtax.conf
[ -z "$(ip -o -4 address show to "$2/32")" ] || exit 0
# Beside what the provider wrote for this card, whatever it is: a second list for one card would take the place of the
# other one at the next start, and the server would be gone.
file=$(networkctl status --no-pager "$card" | sed -n 's/^ *Network File: *//p')
[ -f "$file" ] || no "$card is not in the hands of systemd-networkd"
long=$(ip -o -4 address show to "$1/32" | sed -n 's/.* inet [0-9.]*\/\([0-9]*\) .*/\1/p')
mkdir -p "/etc/systemd/network/${file##*/}.d"
printf '[Network]\nAddress=%s/%s\n' "$2" "$long" > "/etc/systemd/network/${file##*/}.d/control-node.conf"
ip address add "$2/$long" dev "$card"
SHELL
  stays "$n" || srv wait "$n" # After a crash its watchdog may run on.
}

# A file on the fourth server's own drive.
pool_device() {
  # shellcheck disable=SC2016 # read by the server
  helper 'umask 077; pool=/var/lib/ayw-pool.img
    [ "$(df --output=avail -BG /var/lib | tail -n 1 | tr -dc 0-9)" -ge 20 ] || { echo "it has less than 20 GiB for the pool" >&2; exit 1; }
    [ -e $pool ] || truncate -s 192G $pool; echo $pool'
}
