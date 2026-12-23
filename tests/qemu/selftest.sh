#!/usr/bin/env bash
# Shows that what a test server starts from is checked each time it is used. It works on a cache of its own; only the
# finished disk is copied over from the real one (made there if it is not there yet). About half a minute.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
image() { bash "$here/image.sh" "$@"; }
disk=$(image base)
dir=$(mktemp -d)
trap 'rm -r -- "$dir"' EXIT
export AYW_CACHE=$dir/cache
# shellcheck source=/dev/null
. "$here/checks.sh"

change() { # one other byte in the middle of the file
  python3 -I - "$1" << 'PY'
import os, sys
with open(sys.argv[1], "r+b") as f:
    f.seek(os.path.getsize(sys.argv[1]) // 2)
    byte = f.read(1)[0]
    f.seek(-1, 1)
    f.write(bytes([byte ^ 1]))
PY
}

# What was downloaded.
release=$dir/cache/virtax-0.1.18/releases/0.1.18
takes 'the published release' image virtax release
takes 'the published release from the cache' image virtax release
for file in virtax-server-linux-x86_64.tar.gz manifest.json SHA256SUMS; do
  cp "$release/$file" "$dir/kept"
  change "$release/$file"
  stops "one byte changed in $file" 'another hash' image virtax release
  cp "$dir/kept" "$release/$file"
done
takes 'the published release with the bytes put back' image virtax release

cd "$dir"
AYW_CACHE=cache says 'a cache that is not named from the root on' "$dir/cache/virtax-0.1.18" image virtax release
cd "$here"

# What was made.
mkdir "$dir/ours"
echo 'not a real program' > "$dir/ours/virtax-vmm"
takes 'our own build' image virtax "$dir/ours"
takes 'our own build from the cache' image virtax "$dir/ours"
cp -R "$dir/ours" "$dir/ours2"
echo 'another one' > "$dir/ours2/virtax-worker"
change "$(echo "$dir"/cache/virtax-ours-*/releases/*/virtax-server-linux-x86_64.tar.gz)"
stops 'one byte changed in our own build' 'another hash' image virtax "$dir/ours"

# Our build as it is loaded from a release: here from a folder, with a list that names it. The programs in it are none.
at=$dir/at/tests/qemu made=$dir/made name=as-you-were-0123456789ab-x86_64.tar.xz
mkdir -p "$at" "$dir/at/virtax/release" "$made/raise"
cp "$here"/*.sh "$at/"
cp "$here/../../virtax/release/install-vx.sh" "$dir/at/virtax/release/"
echo 'no program either' | tee "$made/virtax-vmm" > "$made/raise/first"
tar -C "$made" -cJf "$dir/$name" .
theirs() { bash "$at/image.sh" "$@"; }
stops 'no list of a release' 'no release of our build yet' theirs ours
printf 'virtax none\nfrom file://%s\nfile %s %s %s\n' "$dir" "$(sha256sum < "$dir/$name" | cut -d' ' -f1)" "$(stat -c %s "$dir/$name")" "$name" > "$at/release.txt"
cp "$dir/$name" "$dir/kept"
change "$dir/$name"
stops 'one byte changed in the build on its way' 'another hash' theirs ours
says 'and nothing of it stays' 0 bash -c "ls '$dir/cache' | grep -c as-you-were-"
rm -- "$dir/$name"
stops 'a build that is not there' "Couldn't open file" theirs ours
cp "$dir/kept" "$dir/$name"
takes 'our build from a release' theirs ours
got=$(theirs ours)
says 'with all that is in it' 'no program either' cat "$got/raise/first"
rm -- "$dir/$name"
takes 'our build from the cache, put into virtax' theirs virtax ours
change "$got/raise/first"
stops 'one byte changed in it afterwards' 'another hash' theirs virtax ours

# A download that goes silent in the middle ends, and says so. Three seconds instead of thirty, or this takes long.
sed -i 's/--speed-time 30/--speed-time 3/; s/--retry 3/--retry 0/' "$at/image.sh"
python3 -I - "$dir/port" << 'PY' &
import os, socket, sys, time
door = socket.create_server(("127.0.0.1", 0))
open(sys.argv[1] + ".new", "w").write(str(door.getsockname()[1]))
os.rename(sys.argv[1] + ".new", sys.argv[1])
s = door.accept()[0]
s.recv(4096)
s.sendall(b"HTTP/1.0 200 OK\r\nContent-Length: 100000\r\n\r\nonly this much")
time.sleep(25)
PY
silent=$!
until [ -f "$dir/port" ]; do sleep 0.1; done
none=$(printf '0%.0s' {1..64})
printf 'from http://127.0.0.1:%s\nfile %s 100000 %s\n' "$(cat "$dir/port")" "$none" "${name/0123/3210}" > "$at/release.txt"
stops 'a download that goes silent' 'stopped coming in' timeout 20 bash "$at/image.sh" ours
kill "$silent"

copy=$dir/cache/$(basename "$disk")
cp "$disk" "$copy"
[ ! -f "$disk.sha256" ] || cp "$disk.sha256" "$copy.sha256"
takes 'the finished disk' image base
change "$copy"
stops 'one byte changed in the finished disk' 'another hash' image base
rm -- "$copy"
# The download is looked at before anything is made of it.
printf 'something else' > "$dir/cache/ubuntu-24.04-ce8aacfc51dc.img"
stops 'another file in the place of the Ubuntu image' 'another hash' timeout 20 bash "$here/image.sh" base

# Whose folder it is.
chmod 755 "$dir/cache"
stops 'a cache that others can look into' 'chmod 700' image virtax release
chmod 700 "$dir/cache"
if [ "$(id -u)" = 0 ]; then
  chown 65534 "$dir/cache"
  stops 'a cache of another owner' 'belongs to' image virtax release
  chown 0 "$dir/cache"
else
  AYW_CACHE=/usr stops 'a cache of another owner' 'belongs to' image virtax release
fi
ln -s "$dir/cache" "$dir/link"
AYW_CACHE=$dir/link stops 'a link in the place of the cache' 'is a link' image virtax release

# What lies in the folder that is handed out, or in the folder that somebody stands in, must not run here.
served=$dir/served
mkdir -p "$served/http"
echo 'a file' > "$served/file.txt"
for name in http/__init__ http/server socket json hashlib; do
  printf 'open("%s", "w").write("ran")\nraise SystemExit("planted")\n' "$dir/ran" > "$served/$name.py"
done
say() { echo "$*"; }
# shellcheck source=/dev/null
. "$here/common.sh"
web='' port=''
cd "$served"
serve . "$dir/web.txt" || true
takes 'the served folder is handed out' curl -fsS -o /dev/null "http://127.0.0.1:${port:-1}/file.txt"
if [ -z "$web" ] || ! kill "$web" 2> /dev/null; then no 'the server for the folder did not run'; else ok 'the server for the folder ran until it was stopped'; fi
takes 'our own build, asked for from there' image virtax "$dir/ours2"
if [ -e "$dir/ran" ]; then no 'a planted Python file ran'; else ok 'no planted Python file ran'; fi
cd "$here"

# The same for each call of Python in these files: -I leaves the present folder and the user's settings out.
calls=$(grep -nE '(^|[^a-z])python3? +(-[^-]|"|[$])' "$here"/*.sh "$here"/../rounds/plain.sh | grep -vE ':[0-9]+: *#')
open=$(grep -vE 'python3? -I' <<< "$calls" || true)
if [ "$(wc -l <<< "$calls")" -ge 9 ] && [ -z "$open" ]; then
  ok "$(wc -l <<< "$calls") calls of Python, each with -I"
else
  no "Python without -I, $(grep -c . <<< "$open") of $(wc -l <<< "$calls"): $(head -1 <<< "${open#"$here"/}" | cut -c1-90)"
fi

# The check of the main control tells the four ends of a round apart. It gets copies of a recorded one.
rounds=$here/../rounds results=$here/../../results
ends() { bash "$rounds/plain.sh" check "$@" > /dev/null 2>&1; echo $?; }
copy_of() { # copy_of <round> <new name>
  mkdir "$dir/$2"
  cp "$results/$1"/* "$dir/$2/"
}
again() { (cd "$dir/$1" && sha256sum -- *.jsonl *.txt meta.json > SHA256SUMS); }
says 'a round that lost everything ends with 0' 0 ends "$results/plain-1"
says 'and says what happened' 'CONTROL plain virtax: connection reset, boot id different, value gone' \
  bash -c "bash '$rounds/plain.sh' check '$results/plain-1' | head -1"
says 'a round without a crash that kept everything ends with 0' 0 ends "$results/plain-calm"
says 'and is no control' 'CALM plain virtax: connection kept, boot id same, value kept' \
  bash -c "bash '$rounds/plain.sh' check '$results/plain-calm' | head -1"
copy_of plain-1 changed
change "$dir/changed/caller.jsonl"
says 'a round with one byte changed ends with 2' 2 ends "$dir/changed"
# What would let the control pass for a wrong reason: x are the caller's lines, c is the console, m the notes of the round.
spoil() { # spoil <new name> <what> <change in Python> [<code that has to come out>]
  copy_of plain-1 "$1"
  python3 -I - "$dir/$1" "$3" << 'PY'
import json, pathlib, sys
at = pathlib.Path(sys.argv[1])
x = [json.loads(line) for line in (at / "caller.jsonl").read_text().splitlines()]
c, m = (at / "console-1.txt").read_text("latin-1"), json.loads((at / "meta.json").read_text())
exec(sys.argv[2])
(at / "caller.jsonl").write_text("".join(json.dumps(line) + "\n" for line in x))
(at / "console-1.txt").write_text(c, "latin-1")
(at / "meta.json").write_text(json.dumps(m))
PY
  again "$1"
  says "$2" "${4:-2}" ends "$dir/$1"
}
spoil quiet 'no answers in the last second before the crash' 'x = [y for y in x if not m["crash_ns"] - 1e9 < y["ns"] < m["crash_ns"]]'
spoil open 'nothing says how the connection ended' 'x = [y for y in x if "end" not in y]'
spoil slow 'the connection ended, but not with a reset' 'x[-1]["end"] = "TimeoutError: timed out"'
spoil itself 'a panic that is not the planted one' 'c = c.replace("syncing: sysrq triggered crash", "syncing: Fatal exception")'
spoil early 'a new connection that the old server still answered' 'n = at / "after.jsonl"; l = [json.loads(y) for y in n.read_text().splitlines()]; l[-2]["ns"] = m["crash_ns"] + 300_000_000; n.write_text("".join(json.dumps(y) + "\n" for y in l[-2:]))'
spoil twice 'one more panic' 'c += "\n[    9.9] Kernel panic - not syncing: Fatal exception\n"'
# The first answer of the new machine: what it says of itself decides whether the value is gone.
first() { # first <change of the answer>
  cat << PY
n = at / 'after.jsonl'; l = [json.loads(y) for y in n.read_text().splitlines()]
for y in l:
    if 'answer' in y: y['answer'].update($1)
n.write_text(''.join(json.dumps(y) + chr(10) for y in l))
PY
}
spoil wrong 'a wrong proof is not a lost value' "$(first 'proof="0" * 64')"
spoil counted 'a machine that counts on is not a new one' "$(first 'count=80')"
spoil unplanted 'a loss for which nothing was planted' 'm["planted"] = 0; c = "nothing\n"' 1
copy_of plain-1 short
grep caller.jsonl "$results/plain-1/SHA256SUMS" > "$dir/short/SHA256SUMS"
says 'a round of which only one file is listed ends with 2' 2 ends "$dir/short"
copy_of plain-1 torn
head -c 3000 "$results/plain-1/caller.jsonl" > "$dir/torn/caller.jsonl"
again torn
says 'a round with half a file ends with 2' 2 ends "$dir/torn"
says 'one round three times is one round' '3 rounds: 1 lost everything, 0 did not, 2 incomplete, 0 invalid' \
  bash -c "bash '$rounds/plain.sh' check '$results/plain-1' '$results/plain-1' '$results/plain-1' | tail -1"

# The caller: no answer is no end that is well.
says 'a caller whom nobody answers ends with an error' 1 bash -c "python3 -I '$rounds/plain.py' ask 127.0.0.1 9 1 '$dir/nobody.jsonl' x --again; echo \$?"
says 'and there is no first answer to wait for' 1 bash -c "python3 -I '$rounds/plain.py' wait '$dir/nobody.jsonl' x 1; echo \$?"

# A console that cannot be read is not one without faults.
mkdir -p "$dir/state/ayw252-1" "$dir/shim"
chmod 700 "$dir/state" "$dir/state/ayw252-1"
echo 'a quiet console' > "$dir/state/ayw252-1/console.txt"
printf '#!/bin/sh\nexit 1\n' > "$dir/shim/tail"
chmod 755 "$dir/shim/tail"
faults() { AYW_STATE=$dir/state AYW_NET=252 PATH=$1 bash "$here/server.sh" faults 1; }
takes 'a console without faults' faults "$PATH"
stops 'a console that cannot be read' 'could not be read' faults "$dir/shim:$PATH"

copy_of plain-1 sick
echo '[    5.0] systemd[1]: segfault at 7f9db17fffb0 ip 0 sp 0 error 46 in libc.so.6 (planted)' > "$dir/sick/faults.txt"
again sick
says 'a round on a server that died of the computer ends with 3' 3 ends "$dir/sick"
says 'and all of them are counted' '4 rounds: 1 lost everything, 0 did not, 1 calm and kept everything, 1 incomplete, 1 invalid' \
  bash -c "bash '$rounds/plain.sh' check '$results/plain-1' '$results/plain-calm' '$dir/changed' '$dir/sick' 2> /dev/null | tail -1"

finish selftest 53
