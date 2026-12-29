#!/usr/bin/env bash
# The hour with four rented servers, tried on virtual ones: each step of docs/METAL-CLUSTER.md with AYW_RIG=metal, up to the
# judges' word, for two rounds one after the other. The four are made by tests/qemu/server.sh as bare Ubuntu. From then on
# all is done on server 4, as in the hour: three.sh runs there, and reaches each server, also the one it runs on, only by a
# login and by a file with its console.
#
#   practice.sh <new folder> [our release]     as root on Linux with KVM: 17 GiB of memory, 27 with our release
#
# They are made as rented ones often are: /boot on a RAID1, where GRUB cannot write, a network that carries 1,450 bytes and
# not 1,500, and ufw, which lets in the login and what ufw.sh says. FULL_WIDTH=yes leaves the network at 1,500. CRASH=no
# stops when the cluster of plain virtax runs and after.sh has looked at it: no server crashes. STAYS=1 makes no server 1 of
# its own: server 4 is server 1 too, with control node 1 and the way in, and it does not crash (three.sh --stays 1).
# OUTSIDE=1 runs three.sh and its callers outside the virtual servers, as on another computer: in a network namespace of
# this one with its own address on their bridge. Then PLANT=1 first plants an up that fails (a known_hosts that does not name
# server 2's address) and shows that no server is restarted after it.
#
# What it does not show: the watchdog of the hardware, which virtual servers do not have and which a program that only says
# yes stands in for; the firmware's minutes at each start; the provider's console and private network; a real network card
# and a real drive; machines that are not nested in another virtual server. No round of it counts.
# AYW_STATE, AYW_CACHE and AYW_NET are those of tests/rounds/three.sh. It takes the same server numbers, 60 to 63.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# -ge 1 ] && [ ! -e "$1" ] || { sed -n '2,/^set -/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
folder=$(realpath -m "$1")
export AYW_NET=${AYW_NET:-160} AYW_STATE=${AYW_STATE:?a folder that is only for this}
subnet=192.168.$AYW_NET virtual=$here/../qemu/server.sh all=(60 61 62 63)
[ "${STAYS:-}" != 1 ] || all=(61 62 63)
work=$(mktemp -d)
console=() second=''
say() { printf '%s practice: %s\n' "$(date -u +%T)" "$*" >&2; }
on() { "$virtual" ssh "$@"; }
ns=aywc$AYW_NET callers=$subnet.5 made_ns=''
outside() { [ "${OUTSIDE:-}" = 1 ]; }
tidy() {
  local n
  # Only what this practice made: a namespace and a cable of these names that it found there are not its own.
  if [ -n "$made_ns" ]; then
    ip netns del "$ns" || true # ignored: it says so, and the list below shows what is left
    ip link del "$ns-o" 2> /dev/null || true # ignored: it went with the namespace
    say "the cables of this computer after: $(ip -br link | awk '{print $1}' | sort | paste -sd' ')"
  fi
  # ignored: one that has ended already
  [ ${#console[@]} = 0 ] || kill "${console[@]}" 2> /dev/null || true
  # ignored: the others go down as well when one does not
  for n in "${all[@]}"; do "$virtual" down "$n" > /dev/null || true; done
  rm -r -- "$work"
}
trap tidy EXIT

worker=5120 control=2048
if [ $# -ge 2 ]; then second=yes worker=8704 control=5632; fi
"$virtual" up 63 --virtax none --mem 4096 --cpus 2
[ "${STAYS:-}" = 1 ] || "$virtual" up 60 --virtax none --mem "$control" --cpus 2
"$virtual" up 61 --virtax none --mem "$worker" --cpus 2
"$virtual" up 62 --virtax none --mem "$worker" --cpus 2

say 'as rented servers are'
for n in "${all[@]}"; do
  card=$(on "$n" "ip -o -4 address show to $subnet.$((n + 10))/32" | awk '{print $2}')
  if [ "$n" = 63 ]; then
    # What the page asks for on server 4.
    on "$n" 'export DEBIAN_FRONTEND=noninteractive; apt-get -qq update; apt-get -qq install --no-install-recommends git jq > /dev/null'
  else
    on "$n" 'cat > raid.sh && bash raid.sh' < "$here/../qemu/raid.sh" > "$work/raid-$n" 2>&1 || { tail -n 5 "$work/raid-$n" >&2; exit 1; }
    # Only because they are so small: see three.sh.
    # shellcheck disable=SC2016 # read by the server
    [ -z "$second" ] || on "$n" 'echo '"'"'GRUB_CMDLINE_LINUX="$GRUB_CMDLINE_LINUX nokaslr"'"'"' > /etc/default/grub.d/90-one-address.cfg; update-grub 2> /dev/null'
  fi
  if [ -z "${FULL_WIDTH:-}" ]; then
    on "$n" 'umask 077; cat > /etc/netplan/70-width.yaml' <<< 'network: {version: 2, ethernets: {outside: {mtu: 1450}}}'
    ip link set "ayw$AYW_NET-$n" mtu 1450
  fi
  { echo 'ufw allow 22/tcp'; bash "$here/ufw.sh" "$((n - 59))" "$card"
    if [ "$n" = 63 ] && [ "${STAYS:-}" = 1 ]; then bash "$here/ufw.sh" 1 "$card"; fi; echo 'ufw --force enable'; } |
    on "$n" 'bash -e' > "$work/ufw-$n"
done
for n in "${all[@]}"; do
  boot=$(on "$n" cat /proc/sys/kernel/random/boot_id)
  on "$n" 'systemctl reboot' || true # ignored: the login ends with the server, and the next lines look for the next Linux
  for _ in $(seq 120); do
    now=$(on "$n" cat /proc/sys/kernel/random/boot_id 2> /dev/null || echo "$boot")
    [ "$now" = "$boot" ] || break
    sleep 1
  done
  [ "$now" != "$boot" ] || { echo "server $n does not come back" >&2; exit 1; }
  "$virtual" wait "$n"
done

say 'server 4 gets the ways in, this repository and the release'
state=/root/state me=$subnet.73
if outside; then
  state=$work/state me=$callers
  [[ $ns =~ ^aywc[0-9]{1,3}$ ]] || { echo "no name of our own for the namespace: $ns" >&2; exit 1; }
  if grep -qx "$ns" <<< "$(ip netns list | awk '{print $1}')" || ip link show "$ns-o" > /dev/null 2>&1 || ip link show "$ns-i" > /dev/null 2>&1; then
    echo "$ns or its cable is there already, and is not this practice's own: nothing is made" >&2; exit 1
  fi
  say "the cables of this computer before: $(ip -br link | awk '{print $1}' | sort | paste -sd' ')"
  made_ns=yes
  ip netns add "$ns"
  ip link add "$ns-o" type veth peer name "$ns-i"
  ip link set "$ns-o" master "ayw$AYW_NET" up
  ip link set "$ns-i" netns "$ns"
  ip -n "$ns" address add "$callers/24" dev "$ns-i"
  ip -n "$ns" link set lo up
  ip -n "$ns" link set "$ns-i" up
  if [ -z "${FULL_WIDTH:-}" ]; then ip link set "$ns-o" mtu 1450; ip -n "$ns" link set "$ns-i" mtu 1450; fi
fi
mkdir -m 700 "$work/state"
cp "$AYW_STATE/key" "$work/state/"
for n in 60 61 62 63; do
  # With STAYS=1 server 1 is server 4: the same login, and a second address on its card for control node 1.
  host=$n
  [ "$n:${STAYS:-}" != 60:1 ] || host=63
  rented=$work/state/metal-$n at=$subnet.$((host + 10))
  mkdir -m 700 "$rented"
  : > "$rented/lock"
  : > "$rented/console.txt"
  cp "$AYW_STATE/ayw$AYW_NET-$host/known_hosts" "$rented/"
  printf 'Host server\n  HostName %s\n  User root\n  IdentityFile %s/key\n  IdentitiesOnly yes\n' "$at" "$state" > "$rented/ssh.conf"
  if [ "$n" = 63 ]; then echo "$n $at"; else echo "$n $at $subnet.$((n + 60))"; fi >> "$work/state/cluster.txt"
done
echo "me $me" >> "$work/state/cluster.txt"
# A copy of these programs with the one stand-in, as a commit of its own: the judges count nothing whose commit is not known. No
# other repository has this one, so nobody can take such a round for a real one.
mkdir "$work/as-you-were"
tar -C "$here/../.." --exclude=./.git --exclude=./target --exclude=./results -c . | tar -C "$work/as-you-were" -x
cat > "$work/as-you-were/tests/metal/watchdog.py" <<'PY'
print("practice: there is no watchdog here")
PY
git -C "$work/as-you-were" init -q
git -C "$work/as-you-were" add .
git -C "$work/as-you-were" -c user.name=practice -c user.email=practice@example.invalid -c commit.gpgsign=false commit -q -m 'A practice, with a stand-in for the watchdog'
repo=/root/as-you-were
if outside; then repo=$work/as-you-were; else tar -C "$work" -cz state as-you-were | on 63 'umask 077; tar -xz --no-same-owner -C /root'; fi
kind=plain words=()
if [ -n "$second" ]; then
  release=$(cd "$2" && pwd)
  kind=ours words=(/root/release/unpacked "${@:3}")
  ! outside || words=("$release" "${@:3}")
  [ "${STAYS:-}" != 1 ] || words+=(--stays 1)
  outside || tar -C "${release%/*}" --transform "s#^${release##*/}#unpacked#" -cz release.txt "${release##*/}" |
    on 63 'mkdir release; tar -xz --no-same-owner -C /root/release'
fi
for n in 60 61 62; do
  [ "$n:${STAYS:-}" != 60:1 ] || continue # It does not crash, and nobody has to hear it.
  if outside; then
    tail -c 0 -F "$AYW_STATE/ayw$AYW_NET-$n/console.txt" 2> /dev/null | python3 -I "$repo/tests/metal/hear.py" "$state/metal-$n/console.txt" &
  else
    tail -c 0 -F "$AYW_STATE/ayw$AYW_NET-$n/console.txt" 2> /dev/null |
      on 63 "python3 -I /root/as-you-were/tests/metal/hear.py $state/metal-$n/console.txt" &
  fi
  console+=($!)
done

# A real crash begins only on the kernel that the plan names (server.sh): here that is the one of these virtual servers.
kernel=$(on 61 'uname -r')
# And each server is started again in the usual way at most RESTARTS times (server.sh), as many as the plan allows.
into=(env AYW_RIG=metal AYW_NET="$AYW_NET" AYW_STATE="$state" AYW_CACHE=/root/cache KERNEL="$kernel" RESTARTS="${RESTARTS:-11}")
if outside; then
  into=(ip netns exec "$ns" env AYW_RIG=metal AYW_NET="$AYW_NET" AYW_STATE="$state" AYW_CACHE="${AYW_CACHE:?}" KERNEL="$kernel" RESTARTS="${RESTARTS:-11}")
fi
there() { # there <words>: on server 4, or outside the virtual servers
  if outside; then "$@"; else on 63 "$(printf '%q ' "$@")"; fi
}
if [ "${CRASH:-yes}" = no ]; then
  say 'the cluster, and no crash'
  there "${into[@]}" bash "$repo/tests/qemu/cluster.sh" up 3
  there "${into[@]}" python3 -I "$repo/tests/rounds/cluster.py" prepare
  there "${into[@]}" RED=yes bash "$repo/tests/metal/after.sh" 'no crash'
  exit
fi
mkdir "$folder"
code=0
runs=/root/runs
! outside || runs=$folder
if outside && [ "${PLANT:-}" = 1 ]; then
  say 'a planted up that fails: no server may be restarted after it'
  boots() { for n in 61 62; do on "$n" cat /proc/sys/kernel/random/boot_id; done | tr '\n' ' '; }
  before=$(boots)
  cp "$state/metal-61/known_hosts" "$work/known_hosts-61"
  echo "203.0.113.61 $(cut -d' ' -f2- "$work/known_hosts-61")" > "$state/metal-61/known_hosts"
  if there "${into[@]}" bash "$repo/tests/rounds/three.sh" "$kind" "$folder/planted" ${words[@]+"${words[@]}"} > "$folder/planted.txt" 2>&1; then
    echo 'the planted up did not fail' >&2; exit 1
  fi
  cp "$work/known_hosts-61" "$state/metal-61/known_hosts"
  after=$(boots)
  # The login with the planted key fails already where up asks whether server 2 reaches the callers, before it starts any
  # server: then cluster.sh has nothing to take down, and three.sh says that they stay as they are.
  grep -q 'the servers were not made ready: they stay as they are' "$folder/planted.txt" ||
    { echo 'three.sh did not say that the servers stay as they are' >&2; exit 1; }
  [ "$before" = "$after" ] || { echo "a server was restarted after the planted up: $before / $after" >&2; exit 1; }
  echo "boots before: $before; after: $after: the same" >> "$folder/planted.txt"
  say 'the planted up failed, and no server was restarted'
fi
# The second round finds servers that nobody switched off, as each one after the first does in the hour: all three restart first.
# After each of them ufw has to have its lines and a full packet has to arrive from machine to machine. After the last one it is
# also shown that this is seen when it is not so: see after.sh.
for round in 1 2; do
  say "round $round"
  there "${into[@]}" THEN="$repo/tests/metal/after.sh" RED="$([ "$round" != 2 ] || echo yes)" bash "$repo/tests/rounds/three.sh" "$kind" \
    "$runs/$round" ${words[@]+"${words[@]}"} || { code=$?; break; }
done
# ignored: without a round there is no folder
outside || on 63 'tar -C /root/runs -cz .' | tar -C "$folder" -xz || true
[ "$code" = 0 ] || exit "$code"
