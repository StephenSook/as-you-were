#!/usr/bin/env bash
# Does a small server with kept memory have its second Linux at every start? Installs it on a virtual server whose memory
# has holes enough for one piece to fail at times, and restarts that server again and again, through its firmware and GRUB.
# Usage: restarts.sh <number of the virtual server> <restarts>
# As for ../install.sh: SERVER_WORDS are those with which server.sh made it (--mem 7168), PROGRAMS names the folder with
# the programs of the second Linux.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../../.." || exit 1
server=${SERVER:-tests/qemu/server.sh}
programs=${PROGRAMS:?names the folder with the programs of the second Linux}
[[ $# = 2 && $2 =~ ^[1-9][0-9]*$ ]] || { sed -n '4s/^# //p' "$0" >&2; exit 2; }
n=$1 restarts=$2 none=0 less=0 unready=0 alone=()

on() { bash "$server" ssh "$n" "$1"; }
restart() {
  local was id
  was=$(on 'cat /proc/sys/kernel/random/boot_id')
  on 'sudo systemctl reboot' > /dev/null 2>&1
  for _ in $(seq 180); do
    id=$(on 'cat /proc/sys/kernel/random/boot_id' 2> /dev/null) && [ -n "$id" ] && [ "$id" != "$was" ] && return
    sleep 1
  done
  echo 'the server does not answer'
  exit 1
}

tar c raise/install raise/image raise/net/image.sh raise/net/raise-net.service virtax/worker/storage/systemd |
  on 'mkdir -p tree/programs && tar x -C tree' && tar c -C "$programs" . | on 'tar x -C tree/programs' || exit 1
on 'sudo bash tree/raise/install/install.sh --region 1 --keep 1 --programs tree/programs 2>&1' || exit 1
echo "the kernel gets: $(on "sudo sed -n 's/^SECOND_WORDS=//p' /var/lib/raise/areas")"
wanted=$(($(on "sudo sed -n 's/^SECOND_MIB=//p' /var/lib/raise/areas") << 20))
[ "$wanted" -gt 0 ] || exit 1
for ((i = 1; i <= restarts; i++)); do
  restart
  # shellcheck disable=SC2016 # it runs over there
  said=$(on 'for _ in $(seq 180); do ! systemctl list-jobs --no-legend | grep -q raise-arm || { sleep 1; continue; }; break; done
    cat /sys/kernel/kexec_crash_size; sudo raise loaded > /dev/null; echo $?; sudo raise status --json | grep -o "\"without_ms\": *[0-9]*" | grep -o "[0-9]*$"
    echo $(($(systemctl show --value -p ExecMainStartTimestampMonotonic virtax-worker) / 1000))
    sudo sed -n "s/^ *\([0-9a-f]*\)-.* : Kernel code$/\1/p" /proc/iomem
    sudo sed -n "s/^ *\([0-9a-f-]*\) : Crash kernel$/\1/p" /proc/iomem' | xargs)
  read -r bytes loaded without worker own where <<< "$said"
  [ -n "$where" ] || [ "${bytes:-}" = 0 ] || { echo "start $i said: $said"; exit 1; }
  if [ "$bytes" = 0 ]; then none=$((none + 1)); elif [ "$bytes" -lt "$wanted" ]; then less=$((less + 1)); fi
  [ "$loaded" = 0 ] || unready=$((unready + 1))
  # Before virtax's worker there is no machine that a crash could end.
  alone+=($((without - worker)))
  echo "start $i: $((bytes >> 20)) MiB at ${where:-no place}, this Linux at $own, raise loaded ends with $loaded, a second Linux waits after $without ms, the worker runs since $worker ms"
done
mapfile -t alone < <(printf '%s\n' "${alone[@]}" | sort -n)
echo "from the worker's start to the second Linux: middle ${alone[restarts / 2]} ms, most ${alone[-1]} ms"
echo "$restarts starts: $none without a place, $less with a smaller one, $unready without a second Linux that waits"
# One restart makes a server ready for another test. That is no series, so it gives no facts.
[ "$restarts" -gt 1 ] || exit $((none + less + unready != 0))
commit=${COMMIT:-$(git rev-parse HEAD)}
fact() { # fact <id> <value> <worst> <unit>
  printf 'FACT {"id": "%s", "value": %s, "unit": "%s", "n": %s, "worst": %s, "commit": "%s", "run": "%s"}\n' \
    "$1" "$2" "$4" "$restarts" "$3" "$commit" "bash tests/qemu/place/restarts.sh <server> $restarts"
}
fact restarts-unprotected "$((none + less + unready))" "$((none + less + unready))" 'starts of an installed server of 7 GiB after which no second Linux waited'
fact restarts-alone "${alone[restarts / 2]}" "${alone[-1]}" "ms from the start of virtax's worker until a second Linux waited, middle"
[ $((none + less + unready)) = 0 ]
