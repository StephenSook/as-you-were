#!/usr/bin/env bash
# Where the kept areas lie in this server's memory, and with which words Linux sets the place of the second one aside.
# At each start Linux puts itself somewhere else. When it lands in the only piece that is large enough for the second one,
# that start has no place for it. Two smaller pieces find room more often. The lower one is taken from the memory below
# 4 GiB, so it is no larger than it has to be, and a server where one piece always fits gets one.
# Usage: place.sh areas <GiB>
#          where that much lies, on the start of the largest piece above 4 GiB. It ends with 1 when no piece holds it.
#        place.sh second <MiB> <start> <bytes>
#          the words for so many MiB. <start> and <bytes>: what the kept areas take at the next start. Then a line with
#          the starts in 100 that would have no place with one piece, and with these words.
# SEEN is the root of another server's files, for the test.
set -euo pipefail
number='[1-9][0-9]{0,5}'
[[ "$*" =~ ^(areas $number|second $number 0x[0-9a-f]+ [0-9]+)$ ]] || { sed -n '6,11s/^# //p' "$0" >&2; exit 2; }
root=${SEEN:-}
free() { sed -n 's/^\([0-9a-f]*\)-\([0-9a-f]*\) : System RAM$/0x\1 0x\2/p' "$root/proc/iomem"; }
[ "$(free | grep -vc '^0x0* 0x0*$')" -gt 0 ] || { echo 'the memory of this server cannot be read: call it as root' >&2; exit 1; }

if [ "$1" = areas ]; then
  # What is below 4 GiB is short, and the second Linux and old devices need it.
  border=$((128 << 20)) best=0 at=''
  while read -r first last; do
    start=$(((first + border - 1) / border * border))
    if [ $((first)) -ge $((4 << 30)) ] && [ $((start + ($2 << 30))) -le $((last + 1)) ] && [ $((last + 1 - first)) -gt "$best" ]; then
      best=$((last + 1 - first)) at=$start
    fi
  done < <(free)
  [ -n "$at" ] || exit 1
  printf '0x%x\n' "$at"
  exit
fi

# From here on all is in MiB. Linux itself is this long, and it sets memory aside on borders of 16.
second=$2 itself=64 border=16 limit=4096
taken=("$(($3 >> 20)) $((($3 + $4) >> 20))")
# Where the boot loader put the system's first files in this start. It does the same in the next one.
log() { if [ -n "$root" ]; then cat "$root/dmesg"; else dmesg && journalctl -k -b -o cat --no-pager; fi 2> /dev/null; }
files=$(log | sed -n 's/.*RAMDISK: \[mem \(0x[0-9a-f]*\)-\(0x[0-9a-f]*\)\].*/\1 \2/p')
files=${files%%$'\n'*}
[ -z "$files" ] || taken+=("$((${files% *} >> 24 << 4)) $(((${files#* } >> 24) + 1 << 4))")

low=() high=() # the pieces of free memory, as <start> <end>
piece() { # piece <start> <end> [<start> <end> of what is taken]...: what is left of it
  local start=$1 end=$2
  shift 2
  if [ $# -gt 0 ]; then
    if [ "${1% *}" -lt "$end" ] && [ "${1#* }" -gt "$start" ]; then
      piece "$start" "${1% *}" "${@:2}"
      start=${1#* }
    fi
    piece "$start" "$end" "${@:2}"
  elif [ $((end - start)) -ge "$itself" ]; then
    if [ "$start" -ge "$limit" ]; then high+=("$start $end"); else low+=("$start $end"); fi
  fi
}
while read -r first last; do piece $((((first - 1) >> 20) + 1)) $(((last + 1) >> 20)) "${taken[@]}"; done < <(free)

slots=0
for part in "${low[@]}" "${high[@]}"; do slots=$((slots + ${part#* } - ${part% *} - itself + 1)); done
[ "$slots" -gt 0 ] || { echo 'no piece of this memory is long enough for Linux' >&2; exit 1; }

# Linux lies in one piece at a time. So a second piece that is large enough is enough, and with one alone there is no
# room when Linux leaves less than that on either side of itself.
misses() { # misses <MiB> <piece>...: in how many of all the places that Linux can take
  local size=$(($1 + border)) fit='' part start end from to
  shift
  for part in "$@"; do
    [ $((${part#* } - ${part% *})) -ge "$size" ] || continue
    [ -z "$fit" ] || { echo 0; return; }
    fit=$part
  done
  [ -n "$fit" ] || { echo "$slots"; return; }
  start=${fit% *} end=$((${fit#* } - itself))
  from=$((end - size > start ? end - size : start)) to=$((start + size < end ? start + size : end))
  echo $((to > from ? to - from : 0))
}
of100() { echo $((($1 * 100 + slots - 1) / slots)); }

one=$(misses "$second" "${low[@]}" "${high[@]}")
best=$one words="crashkernel=${second}M"
# Linux by itself takes 256 below when the place is above. The upper piece has to hold all that is loaded.
for ((upper = second - 256; upper >= 512 && best > 0; upper -= 64)); do
  lower=$((second - upper))
  bad=$(($(misses "$upper" "${high[@]}") + $(misses "$lower" "${low[@]}")))
  if [ "$bad" -lt "$best" ]; then best=$bad words="crashkernel=${upper}M,high crashkernel=${lower}M,low"; fi
done
echo "$words"
echo "$(of100 "$one") $(of100 "$best")"
