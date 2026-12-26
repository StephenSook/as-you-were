#!/usr/bin/env bash
# How many machines does virtax place on a protected server whose kept region is larger than twice the memory that is left for
# its own Linux? Then with `overcommit` as docs/INSTALL.md says: is a machine refused that is larger than what that Linux has
# free, how many are placed now, does each of them answer when all have written their memory, and does a new machine get a place
# after a crash and after the restart? About 20 minutes.
#
#   room.sh <n> <folder> <out>    <folder> as release.sh made it, <n> is the number of the server (server.sh). It is made anew.
#                                 <out> is made: rows.jsonl has one row for each look, beside it is what the programs said
#
# AYW_NET, AYW_STATE and AYW_CACHE as for server.sh. MEM, REGION and KEEP are the sizes: 14336 MiB, 8 and 1 GiB. The server is
# down afterwards and keeps its disk.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# = 3 ] || { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/room.sh" >&2; exit 2; }
n=$1 from=$(cd "$2" && pwd) mem=${MEM:-14336} region=${REGION:-8} keep=${KEEP:-1} each=512
mkdir "$3" "$3/package"
out=$(cd "$3" && pwd) dir=$out/package
# shellcheck source=/dev/null
. "$here/checks.sh"
server() { bash "$here/server.sh" "$@"; }
# A quarter of an hour is longer than anything here takes. Without it one call that never comes back holds the test.
on() { timeout 900 bash "$here/server.sh" ssh "$n" "$@" < /dev/null; }
leave() { server down "$n" --hard > /dev/null || true; } # ignored: what the checks said is the result, and down names what is left
trap leave EXIT
machines=()

look() { # look <what> [<more, as JSON>]: a row with what the server, its region and virtax say now
  on "jq -cn --arg what '$1' --argjson more '${2:-null}' --arg at \"\$(date -u +%T)\" \
    --argjson memory \"\$(awk '/^Mem(Total|Available):/ {printf \"%s%d\", (n++ ? \",\" : \"[\"), \$2 / 1024} END {print \"]\"}' /proc/meminfo)\" \
    --argjson kernel \"\$(awk '/^(PageTables|SecPageTables|Slab):/ {n += \$2} END {print n}' /proc/meminfo)\" \
    --argjson region \"\$(raise status --json | jq -c .region)\" --argjson node \"\$(vx node get worker-0 --json)\" \
    '{at: \$at, what: \$what, machines: ${#machines[@]}, linux_mib: \$memory[0], linux_free_mib: \$memory[1], kernel_kib: \$kernel,
      region_left_mib: (\$region.left / 1048576 | floor), may_take_mib: (\$region.may_take / 1048576 | floor),
      vx: (\$node | {memoryTotal, memoryInUse, memoryGiven} | map_values((. // 0) / 1048576 | floor)), overcommit: \$node.overcommit, more: \$more}'" |
    tee -a "$out/rows.jsonl"
}
refused() { jq -Rs . "$out/refused.txt" | tr -d "'"; }
make() { # make <MiB>: orders a machine. Its name goes to $made, or nothing when virtax has no room for a minute
  local disk code end=$((SECONDS + 60))
  made='' disk=$(on "disk=\$(vx disk copy \$(cat /root/python.disk) --json | jq -r .id); vx disk wait \$disk > /dev/null; echo \$disk")
  while :; do
    code=0
    made=$(on "vx machine create $disk --cpus 1 --memory ${1}M --net eth0=$net --wait --json -- sleep infinity" 2> "$out/refused.txt") || code=$?
    if [ "$code" = 0 ]; then made=$(jq -r .id <<< "$made"); return; fi
    made=''
    [ "$code" = 5 ] || { cat "$out/refused.txt" >&2; return 1; }
    [ $SECONDS -lt $end ] || break
    sleep 5
  done
  on "vx disk remove $disk" > /dev/null
}
fill() { # orders machines until there is no room, or as many as would have the whole region
  while [ $((${#machines[@]} * each)) -lt $((region * 1024)) ]; do
    make $each
    [ -n "$made" ] || return 0
    machines+=("$made")
    look made
  done
}
same() { # the start of each machine, one line each. A machine that says nothing for 30 s has none
  local machine
  for machine in "${machines[@]}"; do
    echo "$machine $(on "timeout 30 vx machine exec $machine -- cat /proc/sys/kernel/random/boot_id" 2> /dev/null || echo 'does not answer')"
  done
}
boot() { on 'cat /proc/sys/kernel/random/boot_id' 2> /dev/null; }
again() { # again <boot id>: waits for the next Linux and for virtax on it
  local now=''
  for _ in $(seq 180); do
    now=$(boot) && [ -n "$now" ] && [ "$now" != "$1" ] && break
    sleep 1
  done
  [ -n "$now" ] && [ "$now" != "$1" ] || { echo 'the server does not come back'; return 1; }
  server wait "$n" > /dev/null
  sleep 15 # virtax's worker says its memory every 10 seconds.
}
restart() {
  local was
  was=$(boot)
  on 'systemctl reboot' > /dev/null 2>&1 || true # ignored: the connection ends with the server, and again looks
  again "$was"
}

read -r _ _ _ name < <(grep -- '-x86_64\.tar\.xz$' "$from/release.txt")
tar -xJf "$from/$name" -C "$dir"
server up "$n" --fresh --virtax "$dir" --mem "$mem" --cpus 4 > "$out/up.txt" 2>&1
server ssh "$n" 'mkdir package && tar -xJ -C package' < "$from/$name"
# Linux puts itself at a random address at each start. On a server this small it can lie in the middle of the only stretch that is
# long enough for the second one. Then there is none, and the server's own Linux has the memory that was meant for it.
# shellcheck disable=SC2016 # read by the server
on 'echo "GRUB_CMDLINE_LINUX=\"\$GRUB_CMDLINE_LINUX nokaslr\"" > /etc/default/grub.d/90-one-address.cfg'
on "cd package && bash raise/install/install.sh --region $region --keep $keep --programs raise/bin 2>&1" > "$out/install.txt"
restart
for _ in $(seq 180); do on 'raise loaded' > /dev/null && break; sleep 1; done
# Without a second one the memory is not divided as docs/INSTALL.md says, and nothing below would tell of such a server.
on 'raise loaded' || { on 'raise status'; exit 2; }
net=$(on 'vx network create --json | jq -r .id')
look 'no machine'
fill
look 'no room for one more, without the setting' "$(refused)"
if [ $(((${#machines[@]} + 2) * each)) -lt $((region * 1024)) ]; then
  # What docs/INSTALL.md says: the region divided by what the server's own Linux has, one digit after the point, rounded down.
  times=$(on 'cat /proc/meminfo' | awk -v region="$region" '/^MemTotal:/ {print int(region * 1048576 / $2 * 10) / 10}')
  same > "$out/start-1.txt"
  on "sed -i '/^\\[\\[worker\\]\\]/a overcommit = $times' /root/cluster/cluster.toml"
  server virtax "$n" "$dir" > "$out/setting.txt" 2>&1 # virtax-install up cluster.toml
  sleep 15
  same > "$out/start-2.txt"
  takes 'the setting stops and starts no machine' cmp "$out/start-1.txt" "$out/start-2.txt"
  look "overcommit = $times"
  # A machine that the region has room for, and that is larger than what the server's own Linux has free by virtax's count.
  large=$(tail -n 1 "$out/rows.jsonl" | jq '.vx.memoryTotal - .vx.memoryInUse + 128')
  make "$large"
  look "a machine of $large MiB: $([ -n "$made" ] && echo made || echo no room)" "$(refused)"
  [ -z "$made" ] || on "vx machine stop $made --force --wait && vx machine remove $made --disks boot" > /dev/null
  fill
  look 'no room for one more, with the setting' "$(refused)"
fi

same > "$out/start-3.txt"
look 'before the machines write'
# Each machine writes all the memory that its Linux has free but 32 MiB, and keeps it.
all="import re, time; free = int(re.search('MemAvailable: *([0-9]+)', open('/proc/meminfo').read())[1]); x = bytearray(b'x') * ((free << 10) - (32 << 20)); time.sleep(86400)"
for machine in "${machines[@]}"; do
  on "systemd-run --quiet --collect vx machine exec $machine -- python3 -I -c \"$all\""
done
sleep 45
# What the pages cost the server's own Linux: kernel_kib here less that of the row before, by the pages that the region lost.
look 'each machine has written its memory'
same > "$out/start-4.txt"
takes 'every machine answers with its memory written' cmp "$out/start-3.txt" "$out/start-4.txt"
was=$(boot)
takes 'a second Linux still waits' on 'raise loaded'
echo "PLANTED: a panic, $(date -u +%T)"
server crash "$n" --by sysrq > "$out/crash.txt" 2>&1
again "$was"
look 'after the crash'
same > "$out/start-5.txt"
takes 'every machine went on over the crash' cmp "$out/start-4.txt" "$out/start-5.txt"
make $each
look "after the crash, one more: $([ -n "$made" ] && echo made || echo no room)" "$(refused)"
[ -z "$made" ] || machines+=("$made")
# Their disks go as well: a disk that is new may not take the last half of the pool, so one more machine would wait for room there.
for machine in "${machines[@]}"; do on "vx machine stop $machine --force --wait && vx machine remove $machine --disks boot" > /dev/null; done
restart
machines=()
make $each
look "after the restart, a machine: $([ -n "$made" ] && echo made || echo no room)"
on 'raise status' > "$out/status.txt" 2>&1 || true # ignored: it says so itself when the server is not protected
finish room 3
