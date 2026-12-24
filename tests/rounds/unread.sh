#!/usr/bin/env bash
# A crash of a server with two machines, after which its record cannot be read. Then no machine can go on, and the server
# starts again. What is asked here is what it says about that. Server <n> is one of tests/rounds/next.sh, ready. The image
# of its second Linux gets a program in front of raise-next that marks the record as not finished (unread.c).
#
#   unread.sh <n> <folder>   one such crash. The folder is made here. It ends with 0 when the crash is written down once and
#                            for no machine, and when vx machine get has the reason for each of the two.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "${SERVER:-$here/../qemu/server.sh}" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/unread.sh" >&2; exit 2; }
say() { printf '%s %s\n' "$(date -u +%T)" "$*" >&2; }
on() { server ssh "$n" "$@"; }
[ $# = 2 ] || usage
n=$1 out=$2
mkdir "$out"

say 'two machines'
for name in one two; do
  # shellcheck disable=SC2016 # this shell is on the server
  on 'disk=$(vx disk copy "$(cat /root/python.disk)" --json | jq -r .id); vx disk wait "$disk" >&2
    vx machine create "$disk" --name '"$name"' --cpus 1 --memory 256M --wait --json -- sleep infinity | jq -r .id'
done > "$out/machines"
[ "$(grep -c '^mch_[a-zA-Z0-9]*$' "$out/machines")" = 2 ] || { echo 'there are not two machines' >&2; exit 2; }

say 'the program in front of raise-next'
"${CC:-gcc}" -static -O2 -Wall -Wextra -Werror -o "$out/next" "$here/unread.c"
on 'mkdir /root/unread; cat > /root/unread/next; chmod 755 /root/unread/next' < "$out/next"
# Linux unpacks one archive after the other, and a file of the second one takes the place of the one before. `raise arm`
# loads only programs from the list of this installation, so for that moment the list has the planted one. The next start
# finds it as it was, and makes the image anew.
# shellcheck disable=SC2016 # this shell is on the server
on 'set -e; cd /root/unread; systemctl stop raise-watch.timer
  cp /usr/lib/raise/raise-next next.real; cp -p /usr/lib/raise/release list
  image=/usr/lib/raise/second-$(uname -r).img
  (cat "$image"; printf "next\nnext.real\n" | cpio -o -H newc --quiet) > image; mv image "$image"
  sed -i "s/^[0-9a-f]*  raise-next\$/$(sha256sum next | cut -d" " -f1)  raise-next/" /usr/lib/raise/release
  /usr/lib/raise/raise arm; /usr/lib/raise/raise loaded
  cp -p list /usr/lib/raise/release; sync' > "$out/arm.txt" || { cat "$out/arm.txt" >&2; exit 2; }

kept=$(on 'ls /keep/machines' | sort)
[ "$kept" = "$(sort "$out/machines")" ] || { echo "NOT A RESULT: this server keeps other machines than the two: $kept" >&2; exit 2; }

boot=$(on cat /proc/sys/kernel/random/boot_id)
echo "$boot" > "$out/died"
size=$(server console "$n" --size)
server crash "$n" > "$out/crash.txt"
say 'the server starts again'
for _ in $(seq 480); do
  # ignored: no answer comes while the server starts, and it is asked again.
  now=$(on 'cat /proc/sys/kernel/random/boot_id; grep -c "raise[.]boot=" /proc/cmdline' 2> /dev/null | xargs || true)
  [[ -z $now || $now == "$boot "* || $now != *' 0' ]] || break
  sleep 0.5
done
[[ $now == *' 0' && $now != "$boot "* ]] || { echo 'the server did not start again by itself' >&2; exit 1; }
for _ in $(seq 240); do
  # ignored: virtax may not answer yet, and what it says at last is judged below.
  on 'vx machine list --json' > "$out/list.json" 2> /dev/null || true
  [ "$(grep -o '"phase": *"running"' "$out/list.json" | wc -l)" != 2 ] || break
  sleep 0.5
done
while read -r machine; do
  # ignored: the comparison below says what is missing.
  on "vx machine get $machine --json" > "$out/$machine.json" < /dev/null || true
done < "$out/machines"
# ignored: without this file the comparison below says what is missing.
on 'cat /keep/raise/crashes.jsonl' > "$out/crashes.jsonl" || true
# ignored: it is only kept with the rest.
on 'cat /keep/raise/went.json' > "$out/went.json" || true
on '/usr/lib/raise/raise status; echo "status ends with $?"' > "$out/status.txt" 2>&1
server console "$n" --from "$size" | tr -d '\r' > "$out/console.txt"
grep -q '^planted: the record of the crash is marked as not finished$' "$out/console.txt" ||
  { grep '^planted: ' "$out/console.txt" >&2 || true; echo 'NOT A RESULT: the record was not spoiled' >&2; exit 2; } # ignored: the next words say it.

python3 -I - "$out" << 'JUDGE'
import json, pathlib, sys
WHY = "the kernel that crashed did not finish writing down its machines"
folder = pathlib.Path(sys.argv[1])
died = (folder / "died").read_text().strip()
wrong = []
written = [json.loads(line) for line in (folder / "crashes.jsonl").read_text().splitlines()]
found = [crash["machine"] for crash in written if crash["boot"] == died]
if found != [None]:
    wrong.append(f"this crash is written down {len(found)} times, for {found}")
for machine in (folder / "machines").read_text().split():
    said = json.loads((folder / f"{machine}.json").read_text() or "{}")
    if WHY not in (said.get("waiting") or ""):
        wrong.append(f"{machine} is {said.get('phase')}, and vx gives no such reason but {said.get('waiting')!r}")
print("\n".join(wrong) or "the crash is written down once, and both machines have the reason")
sys.exit(bool(wrong))
JUDGE
