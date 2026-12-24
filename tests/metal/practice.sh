#!/usr/bin/env bash
# The hour with four rented servers, tried on virtual ones: each step that three.sh takes with AYW_RIG=metal, up to the
# judges' word, for two rounds one after the other. The four are made by tests/qemu/server.sh as bare Ubuntu, and from then on they are reached only as rented
# ones are: by a login and by a file with their console.
#
#   practice.sh <new folder> [our release]     as root on Linux with KVM: 14 GiB of memory, 24 with our release
#
# What it does not show: the watchdog of the hardware, which virtual servers do not have and which a program that only says
# yes stands in for; the firmware's minutes at each start; the provider's console and private network; a real network card
# and a real drive; machines that are not nested in another virtual server. No round of it counts.
# AYW_STATE, AYW_CACHE and AYW_NET are those of tests/rounds/three.sh. It takes the same server numbers, 60 to 63. The
# callers get a network of their own with one cable to the servers, as if they were on another computer. So nothing here has to
# let the servers in.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# -ge 1 ] && [ ! -e "$1" ] || { sed -n '2,/^set -/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
folder=$(realpath -m "$1")
export AYW_NET=${AYW_NET:-160} AYW_STATE=${AYW_STATE:?a folder that is only for this}
subnet=192.168.$AYW_NET virtual=$here/../qemu/server.sh callers=ayw$AYW_NET-callers cable=ayw$AYW_NET-c
work=$(mktemp -d)
console=() second=''
tidy() {
  local n
  # ignored: one that has ended already
  [ ${#console[@]} = 0 ] || kill "${console[@]}" 2> /dev/null || true
  # ignored: it may not have come that far. The cable goes with its network
  ip netns delete "$callers" 2> /dev/null || true
  # ignored: the others go down as well when one does not
  for n in 60 61 62 63; do "$virtual" down "$n" > /dev/null || true; done
  rm -r -- "$work"
}
trap tidy EXIT

# A copy of these programs with the one stand-in, as a commit of its own: the judges count nothing whose commit is not known. No
# other repository has this one, so nobody can take such a round for a real one.
mkdir "$work/tree"
tar -C "$here/../.." --exclude=./.git --exclude=./target --exclude=./results -c . | tar -C "$work/tree" -x
cat > "$work/tree/tests/metal/watchdog.py" <<'PY'
print("practice: there is no watchdog here")
PY
git -C "$work/tree" init -q
git -C "$work/tree" add .
git -C "$work/tree" -c user.name=practice -c user.email=practice@example.invalid -c commit.gpgsign=false commit -q -m 'A practice, with a stand-in for the watchdog'

worker=5120 control=2048
if [ $# -ge 2 ]; then second=yes worker=8704 control=5632; fi
"$virtual" up 63 --virtax none --mem 1536 --cpus 2
"$virtual" up 60 --virtax none --mem "$control" --cpus 2
"$virtual" up 61 --virtax none --mem "$worker" --cpus 2
"$virtual" up 62 --virtax none --mem "$worker" --cpus 2
: > "$AYW_STATE/cluster.txt"
for n in 60 61 62 63; do
  own=$AYW_STATE/ayw$AYW_NET-$n rented=$AYW_STATE/metal-$n at=$subnet.$((n + 10))
  [ -d "$rented" ] || mkdir -m 700 "$rented"
  : > "$rented/lock"
  cp "$own/known_hosts" "$rented/"
  printf 'Host server\n  HostName %s\n  User root\n  IdentityFile %s/key\n  IdentitiesOnly yes\n' "$at" "$AYW_STATE" > "$rented/ssh.conf"
  if [ "$n" = 63 ]; then echo "$n $at"; else echo "$n $at $subnet.$((n + 60))"; fi >> "$AYW_STATE/cluster.txt"
  [ "$n" != 63 ] || continue
  # Only because they are so small: see three.sh.
  # shellcheck disable=SC2016 # read by the server
  [ -z "$second" ] || "$virtual" ssh "$n" 'echo '"'"'GRUB_CMDLINE_LINUX="$GRUB_CMDLINE_LINUX nokaslr"'"'"' > /etc/default/grub.d/90-one-address.cfg'
  : > "$rented/console.txt"
  tail -c 0 -F "$own/console.txt" 2> /dev/null | python3 -I "$here/hear.py" "$rented/console.txt" &
  console+=($!)
done
echo "me $subnet.2" >> "$AYW_STATE/cluster.txt"
ip netns add "$callers"
ip link add "$cable" type veth peer name cable netns "$callers"
ip link set "$cable" master "ayw$AYW_NET" up
ip -n "$callers" link set lo up
ip -n "$callers" address add "$subnet.2/24" dev cable
ip -n "$callers" link set cable up
# Nothing can be loaded from there.
[ -n "$second" ] || "$here/../qemu/image.sh" virtax release > /dev/null

export AYW_RIG=metal
mkdir "$folder"
words=()
kind=plain
if [ $# -ge 2 ]; then kind=ours words=("$(cd "$2" && pwd)" "${@:3}"); fi
# The second round finds servers that nobody switched off, as each one after the first does in the hour: all three restart first.
for round in 1 2; do
  ip netns exec "$callers" bash "$work/tree/tests/rounds/three.sh" "$kind" "$folder/$round" ${words[@]+"${words[@]}"}
done
