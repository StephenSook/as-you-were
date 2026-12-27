#!/usr/bin/env bash
# In how many starts does a server have no place for the second Linux? Starts servers of 6, 7 and 8 GiB of QEMU's two
# kinds, with 1 GiB for the region and 1 GiB for the kept disk, again and again: with one piece of 2048 MiB, and with the
# words that raise/install/place.sh gives for that server. These are starts without a boot loader and without a system:
# Linux decides on the place before either would count.
# Usage: starts.sh <starts of each kind> <new folder for the results>
# KERNEL is the Linux that starts, else the one that runs here. What is built for the starts stays in <folder>/made.
set -euo pipefail
[[ $# = 2 && $1 =~ ^[1-9][0-9]*$ ]] || { sed -n '6,7s/^# //p' "$0" >&2; exit 2; }
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) n=$1 out=$2
place=$here/../../../raise/install/place.sh kernel=${KERNEL:-/boot/vmlinuz-$(uname -r)}
second=2048 at=$((4 << 30)) kept=$((2 << 30))
mkdir "$out" "$out/made"
made=$(cd "$out/made" && pwd)
"${CC:-cc}" -O2 -Wall -Wextra -Werror -static -o "$made/init" "$here/init.c"
(cd "$made" && cpio -o -H newc --quiet <<< init > init.cpio)

start() { # start <MiB> <board> <words>...: what the start says, and nothing else
  timeout 60 qemu-system-x86_64 -M "$2" -nodefaults -no-reboot -display none -enable-kvm -cpu host -m "$1" -smp 1 \
    -kernel "$kernel" -initrd "$made/init.cpio" -serial stdio -append "console=ttyS0 quiet panic=-1 ${*:3}" \
    < /dev/null 2>&1 | tr -d '\r' | sed -n 's/^START //p'
}
starts() { # starts <MiB> <board> <name> <words>: a line for each start, then the sum
  local i said bytes linux where none=0 less=0
  for ((i = 0; i < n; i++)); do
    said=$(start "$1" "$2" "memmap=1024M\$$at memmap=1024M!$((at + (kept >> 1))) kho=off $4") ||
      { echo "a start of $1 $2 did not end" >&2; exit 1; }
    bytes=$(sed -n 's/^bytes //p' <<< "$said")
    [ -n "$bytes" ] || { echo "a start of $1 $2 said nothing" >&2; exit 1; }
    if [ "$bytes" = 0 ]; then none=$((none + 1)); elif [ "$bytes" -lt $((second << 20)) ]; then less=$((less + 1)); fi
    linux=$(sed -n 's/^ *\([0-9a-f]*\)-.* : Kernel code$/\1/p' <<< "$said")
    where=$(sed -n 's/^ *\([0-9a-f-]*\) : Crash kernel$/\1/p' <<< "$said" | xargs)
    echo "$1 $2 $3 $bytes Linux $linux place $where" >> "$out/starts.txt"
  done
  echo "$1 $2 $3: $4: none $none, smaller $less of $n" | tee -a "$out/sums.txt"
  all[$3]=$((${all[$3]:-0} + n)) nones[$3]=$((${nones[$3]:-0} + none)) lesses[$3]=$((${lesses[$3]:-0} + less))
}

declare -A all nones lesses
for mib in 6144 7168 8192; do
  for board in q35 pc; do
    # What place.sh reads on a server where nothing of ours is yet.
    seen=$made/$mib-$board
    mkdir -p "$seen/proc"
    start "$mib" "$board" > "$seen/dmesg"
    grep ' : System RAM$' "$seen/dmesg" > "$seen/proc/iomem"
    said=$(SEEN=$seen bash "$place" second "$second" "$(printf '0x%x' "$at")" "$kept")
    echo "$mib $board: starts of 100 that place.sh expects to fail, with one piece and with its words: ${said#*$'\n'}" |
      tee -a "$out/sums.txt"
    starts "$mib" "$board" one "crashkernel=${second}M"
    starts "$mib" "$board" placed "${said%%$'\n'*}"
  done
done

commit=${COMMIT:-$(git -C "$here" rev-parse HEAD)}
fact() { # fact <id> <value> <unit> <n>
  printf 'FACT {"id": "%s", "value": %s, "unit": "%s", "n": %s, "worst": %s, "commit": "%s", "run": "%s"}\n' \
    "$1" "$2" "$3" "$4" "$2" "$commit" "bash tests/qemu/place/starts.sh $n <folder>"
}
for name in one placed; do
  if [ "$name" = one ]; then words='one piece'; else words='the words of place.sh'; fi
  fact "place-$name-none" "${nones[$name]}" "starts without a place for the second Linux, with $words" "${all[$name]}"
  fact "place-$name-less" "${lesses[$name]}" "starts with a smaller place than asked for, with $words" "${all[$name]}"
done | tee "$out/facts.txt"
(cd "$out" && sha256sum sums.txt starts.txt facts.txt > SHA256SUMS)
