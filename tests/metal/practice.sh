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
# stops when the cluster of plain virtax runs and after.sh has looked at it: no server crashes.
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
work=$(mktemp -d)
console=() second=''
say() { printf '%s practice: %s\n' "$(date -u +%T)" "$*" >&2; }
on() { "$virtual" ssh "$@"; }
tidy() {
  local n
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
"$virtual" up 60 --virtax none --mem "$control" --cpus 2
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
  { echo 'ufw allow 22/tcp'; bash "$here/ufw.sh" "$((n - 59))" "$card"; echo 'ufw --force enable'; } | on "$n" 'bash -e' > "$work/ufw-$n"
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
state=/root/state
mkdir -m 700 "$work/state"
cp "$AYW_STATE/key" "$work/state/"
for n in "${all[@]}"; do
  rented=$work/state/metal-$n at=$subnet.$((n + 10))
  mkdir -m 700 "$rented"
  : > "$rented/lock"
  : > "$rented/console.txt"
  cp "$AYW_STATE/ayw$AYW_NET-$n/known_hosts" "$rented/"
  printf 'Host server\n  HostName %s\n  User root\n  IdentityFile %s/key\n  IdentitiesOnly yes\n' "$at" "$state" > "$rented/ssh.conf"
  if [ "$n" = 63 ]; then echo "$n $at"; else echo "$n $at $subnet.$((n + 60))"; fi >> "$work/state/cluster.txt"
done
echo "me $subnet.73" >> "$work/state/cluster.txt"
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
tar -C "$work" -cz state as-you-were | on 63 'umask 077; tar -xz --no-same-owner -C /root'
kind=plain words=()
if [ -n "$second" ]; then
  release=$(cd "$2" && pwd)
  kind=ours words=(/root/release/unpacked "${@:3}")
  tar -C "${release%/*}" --transform "s#^${release##*/}#unpacked#" -cz release.txt "${release##*/}" | on 63 'mkdir release; tar -xz --no-same-owner -C /root/release'
fi
for n in 60 61 62; do
  tail -c 0 -F "$AYW_STATE/ayw$AYW_NET-$n/console.txt" 2> /dev/null |
    on 63 "python3 -I /root/as-you-were/tests/metal/hear.py $state/metal-$n/console.txt" &
  console+=($!)
done

into=(env AYW_RIG=metal AYW_NET="$AYW_NET" AYW_STATE="$state" AYW_CACHE=/root/cache)
if [ "${CRASH:-yes}" = no ]; then
  say 'the cluster, and no crash'
  on 63 "${into[*]} bash /root/as-you-were/tests/qemu/cluster.sh up 3"
  on 63 "${into[*]} python3 -I /root/as-you-were/tests/rounds/cluster.py prepare"
  on 63 "${into[*]} RED=yes bash /root/as-you-were/tests/metal/after.sh 'no crash'"
  exit
fi
mkdir "$folder"
code=0
# The second round finds servers that nobody switched off, as each one after the first does in the hour: all three restart first.
# After each of them ufw has to have its lines and a full packet has to arrive from machine to machine. After the last one it is
# also shown that this is seen when it is not so: see after.sh.
for round in 1 2; do
  say "round $round"
  on 63 "$(printf '%q ' "${into[@]}" \
    THEN=/root/as-you-were/tests/metal/after.sh RED="$([ "$round" != 2 ] || echo yes)" bash /root/as-you-were/tests/rounds/three.sh "$kind" "/root/runs/$round" \
    ${words[@]+"${words[@]}"})" || { code=$?; break; }
done
# ignored: without a round there is no folder
on 63 'tar -C /root/runs -cz .' | tar -C "$folder" -xz || true
[ "$code" = 0 ] || exit "$code"
