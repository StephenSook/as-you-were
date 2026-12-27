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
virtax=$(sed -n 's/^version //p' "$here/virtax.txt")
release=$dir/cache/virtax-$virtax/releases/$virtax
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
AYW_CACHE=cache says 'a cache that is not named from the root on' "$dir/cache/virtax-$virtax" image virtax release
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
cp "$here"/*.sh "$here/virtax.txt" "$at/"
cp "$here/../../virtax/release/install-vx.sh" "$dir/at/virtax/release/"
echo 'no program either' | tee "$made/virtax-vmm" > "$made/raise/first"
sum=$(sha256sum < "$made/raise/first" | cut -d' ' -f1)
printf '{"files": {"virtax-vmm": {"sha256": "%s"}, "raise/first": {"sha256": "%s"}}}' "$sum" "$sum" > "$made/manifest.json"
tar -C "$made" -cJf "$dir/$name" .
listed() { # listed <archive>: the list then names this one, with its true hash
  printf 'virtax none\nfrom file://%s\nfile %s %s %s\n' "$dir" "$(sha256sum < "$dir/$1" | cut -d' ' -f1)" "$(stat -c %s "$dir/$1")" "$1" > "$at/release.txt"
}
theirs() { bash "$at/image.sh" "$@"; }
stops 'no list of a release' 'no release of our build yet' theirs ours
# Two that are what their hash says, and are not whole all the same: one was cut off, in one a part is missing.
head -c "$(($(stat -c %s "$dir/$name") - 60))" "$dir/$name" > "$dir/as-you-were-1111-x86_64.tar.xz"
tar -C "$made" --exclude ./raise -cJf "$dir/as-you-were-2222-x86_64.tar.xz" .
listed as-you-were-1111-x86_64.tar.xz
stops 'a build that was cut off' 'could not be unpacked' theirs virtax ours
stops 'and also the next time' 'could not be unpacked' theirs virtax ours
listed as-you-were-2222-x86_64.tar.xz
stops 'a build without one of its parts' 'raise/first is not there' theirs virtax ours
listed "$name"
cp "$dir/$name" "$dir/kept"
change "$dir/$name"
stops 'one byte changed in the build on its way' 'another hash' theirs ours
says 'and nothing of it stays' '' find "$dir/cache" -name "$name*"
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

# A download that goes silent in the middle ends, and says so. A second instead of up to sixty, or this takes long. The rest of
# loading is in test_loading.py.
sed -i "s/10 200000.n20 50000.n60 5000/1 2000/" "$at/image.sh"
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
stops 'a download that goes silent' 'did not come in . s from any address' timeout 20 bash "$at/image.sh" ours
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

# A disk that is not finished: a person has to read why. A program with QEMU's name stands in for a slow or broken computer.
small=$dir/small.qcow2
qemu-img create -q -f qcow2 "$small" 1M
sum=$(sha256sum < "$small" | cut -d' ' -f1)
cp "$small" "$dir/cache/ubuntu-24.04-${sum:0:12}.img"
sed -i "s/^ubuntu_sha=.*/ubuntu_sha=$sum/; s/most=900/most=2/" "$at/image.sh"
mkdir "$dir/cache/packages"
echo 'no package' > "$dir/cache/packages/none_1_all.deb"
echo "$(sha256sum < "$dir/cache/packages/none_1_all.deb" | cut -d' ' -f1) 11 pool/none_1_all.deb" > "$at/packages.txt"
mkdir "$dir/qemu"
cat > "$dir/qemu/qemu-system-x86_64" << 'PLANTED'
#!/bin/bash
for word in "$@"; do case $word in file:*) console=${word#file:} ;; esac; done
printf '[    1.0] Linux says something\r\nE: %s (planted)\r\n' "$SAYS" > "$console"
[ "$SAYS" != broken ] || echo AYW-IMAGE-FAILED >> "$console"
[ "$SAYS" != slow ] || sleep 20
PLANTED
chmod 755 "$dir/qemu/qemu-system-x86_64"
for says in 'slow:not finished after 0 min 2 s, so its virtual computer was stopped' 'broken:a step on the way to the disk failed after 0 min' 'gone:ended after 0 min 0 s with 0, before'; do
  export SAYS=${says%%:*}
  PATH=$dir/qemu:$PATH stops "a disk that is not finished, $SAYS" "${says#*:}" bash "$at/image.sh" base
  PATH=$dir/qemu:$PATH stops 'and what was said last' "^E: $SAYS (planted)" bash "$at/image.sh" base
done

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
calls=$(grep -nE '((^|[^a-z])python3?|[$]python"?) +(-[^-]|"|[$])' "$here"/*.sh "$here"/../rounds/plain.sh "$here/../../try" | grep -vE ':[0-9]+: *#')
open=$(grep -vE 'python3?"? -I' <<< "$calls" || true)
if [ "$(wc -l <<< "$calls")" -ge 12 ] && [ "$(grep -c '/try:' <<< "$calls")" = 5 ] && [ -z "$open" ]; then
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
says 'and says what happened' 'CONTROL plain virtax v0.1.18: connection reset, boot id different, value gone' \
  bash -c "bash '$rounds/plain.sh' check '$results/plain-1' | head -1"
says 'a round without a crash that kept everything ends with 0' 0 ends "$results/plain-calm"
says 'and is no control' 'CALM plain virtax v0.1.18: connection kept, boot id same, value kept' \
  bash -c "bash '$rounds/plain.sh' check '$results/plain-calm' | head -1"
says 'a round after which nobody says a word to the old caller ends with 0' 0 ends "$results/try-github-6"
says 'and says so' 'CONTROL plain virtax v0.1.18: connection silent, boot id different, value gone' \
  bash -c "bash '$rounds/plain.sh' check '$results/try-github-6' | head -1"
# A caller whose last question had arrived never finds out. One whose question had not is another case, and nothing is said of it.
for left in 0 10; do
  copy_of try-github-6 "arrived-$left"
  sed -i "s/\"end\": \"TimeoutError: timed out\"/&, \"unconfirmed\": $left/" "$dir/arrived-$left/caller.jsonl"
  again "arrived-$left"
  says "a silence with $left bytes that were not confirmed" "$((left == 0))" \
    bash -c "bash '$rounds/plain.sh' check '$dir/arrived-$left' | grep -c 'new connection. Its last question had arrived before the crash' || [ \$? = 1 ]"
done
copy_of plain-1 changed
change "$dir/changed/caller.jsonl"
says 'a round with one byte changed ends with 2' 2 ends "$dir/changed"
# What would let a round pass for a wrong reason: x are the caller's lines, c is the console, m the notes of the round. The
# reason that comes out has to be the one that was put in, and the only one: or a check may be gone, and another one hides that.
spoil() { # spoil <new name> <what> <beginning of the reason> <change in Python>
  local of=plain-1 said code=0
  [[ $1 != calm* ]] || of=plain-calm
  [[ $1 != silent* ]] || of=try-github-6
  copy_of "$of" "$1"
  python3 -I - "$dir/$1" "$4" << 'PY'
import json, pathlib, sys
at = pathlib.Path(sys.argv[1])
def lines(name, change):
    said = [json.loads(line) for line in (at / name).read_text().splitlines()]
    change(said)
    (at / name).write_text("".join(json.dumps(line) + "\n" for line in said))
def answers(name, **new):
    lines(name, lambda said: [y["answer"].update(new) for y in said if "answer" in y])
x = [json.loads(line) for line in (at / "caller.jsonl").read_text().splitlines()]
c, m = (at / "console-1.txt").read_text("latin-1"), json.loads((at / "meta.json").read_text())
exec(sys.argv[2])
(at / "caller.jsonl").write_text("".join(json.dumps(line) + "\n" for line in x))
(at / "console-1.txt").write_text(c, "latin-1")
(at / "meta.json").write_text(json.dumps(m))
PY
  again "$1"
  said=$(bash "$rounds/plain.sh" check "$dir/$1" 2>&1) || code=$?
  said=${said%%$'\n'*}
  if [ "$code" = 2 ] && [[ $said == "INCOMPLETE $1: $3"* && $said != *'; '* ]]; then ok "$2"; else no "$2: $code, $said"; fi
}
spoil quiet 'no answers in the last second before the crash' 'no answer shortly before the crash' \
  'x = [y for y in x if y["ns"] < m["crash_ns"] - 1e9 or "end" in y]'
spoil quiet-late 'no answers in that second, and new ones only after the panic' 'no answer shortly before the crash' \
  'o = m["crash_ns"]; m["panic_after_ns"] = o + 1; x = [{**y, "ns": o - 10 ** 9 if o - 10 ** 9 < y["ns"] < o else y["ns"]} for y in x]'
spoil open 'nothing says how the connection ended' 'caller.jsonl: line' 'x = [y for y in x if "end" not in y]'
spoil slow 'the connection ended, but not with a reset' 'the connection ended with TimeoutError' 'x[-1]["end"] = "TimeoutError: timed out"'
spoil silent-short 'a silence that was cut short' 'the connection ended with TimeoutError' 'x[-1]["ns"] -= 300 * 10 ** 9'
spoil silent-idle 'a silence without a question' 'the connection ended with TimeoutError' 'del x[-2]'
spoil silent-late 'a silence after a question that was asked late' 'the connection ended with TimeoutError' 'x[-2]["ns"] = x[-1]["ns"] - 10 ** 9'
spoil silent-alive 'a silence after an answer that did come after the crash' 'the connection ended with TimeoutError: timed out, which is no reset, and it had still answered' \
  'x[-3]["ns"], x[-2]["ns"] = m["crash_ns"] + 4 * 10 ** 9, m["crash_ns"] + 4 * 10 ** 9 + 1'
spoil silent-alone 'a silence beside a new Linux that never answered' 'after.jsonl: line' 'lines("after.jsonl", lambda said: said.__delitem__(-2))'
spoil itself 'a panic that is not the planted one' '1 panics on the console, 0 of them by sysrq' \
  'c = c.replace("syncing: sysrq triggered crash", "syncing: Fatal exception")'
spoil twice 'one more panic' '2 panics on the console, 1 of them' 'c += "\n[    9.9] Kernel panic - not syncing: Fatal exception\n"'
spoil early 'a new connection that the old server still answered' 'the new connection was answered before' \
  'lines("after.jsonl", lambda said: [said.__delitem__(slice(-3)), *(y.update(ns=m["crash_ns"] + 300_000_000) for y in said)])'
# On the open connection one machine answers, each question once.
spoil lie 'a wrong answer among right ones' 'a wrong answer on the open connection' 'x[41]["answer"]["proof"] = "0" * 64'
spoil other 'an answer of another machine among them' 'not one machine' 'x[41]["answer"]["boot"] = m["server_boot_after"]'
spoil jumped 'a question that was not asked in its turn' 'caller.jsonl: line 41 of' 'x[40]["asked"]["q"] = 7'
spoil unasked 'an answer without its question' 'caller.jsonl: line 41 of' 'del x[40]'
spoil given 'a value that was never handed over' 'caller.jsonl: line 1 of' 'del x[0]["asked"]["keep"]'
spoil strange 'a line that says something else' 'caller.jsonl: line 42 of' 'x[41]["note"] = "by hand"'
spoil backwards 'a clock that goes back' 'caller.jsonl: its times' 'x[40]["ns"] = x[30]["ns"]'
spoil recounted 'a machine that counts one question twice' 'the machine did not count' 'x[41]["answer"]["count"] += 1'
# The first caller of all, who shows that the machine was new.
spoil used 'a machine that had a value before' 'start.jsonl does not show a new machine' 'answers("start.jsonl", proof="0" * 64)'
spoil mute 'no first caller' 'start.jsonl: nothing is in it' 'lines("start.jsonl", lambda said: said.clear())'
spoil half 'a first answer to no question' 'start.jsonl: line' 'lines("start.jsonl", lambda said: said.__delitem__(-3))'
spoil cut 'a first caller without an ending' 'start.jsonl: line' 'lines("start.jsonl", lambda said: said.pop())'
spoil broken 'a first caller that ended badly' 'start.jsonl: line' 'lines("start.jsonl", lambda said: said[-1].update(end="ConnectionResetError: reset"))'
spoil later 'a first caller that came after the others' 'the three callers and the crash' \
  'lines("start.jsonl", lambda said: [y.update(ns=y["ns"] + 10 ** 10) for y in said])'
spoil own 'a build of ours, which is not the control' 'it was not virtax as its makers publish it' 'm["virtax"] = m["virtax"].replace(",", "+ayw.0123456789ab,")'
spoil nameless 'a server without a boot id' 'a boot id is none' 'm["server_boot_before"] = ""'
# The first answer of the new machine: what it says of itself decides whether the value is gone.
spoil blank 'a new machine without a boot id' 'a boot id is none' 'answers("after.jsonl", boot="")'
spoil half-new 'an answer to no question of the new caller' 'after.jsonl: line' 'lines("after.jsonl", lambda said: said.__delitem__(-3))'
spoil cut-new 'a new caller without an ending' 'after.jsonl: line' 'lines("after.jsonl", lambda said: said.pop())'
spoil broken-new 'a new caller that ended badly' 'after.jsonl: line' 'lines("after.jsonl", lambda said: said[-1].update(end="TimeoutError: timed out"))'
spoil other-new 'an answer to another question of the new caller' 'after.jsonl: line' 'answers("after.jsonl", q=7)'
spoil sooner 'a new caller that came before the crash' 'the three callers and the crash' \
  'lines("after.jsonl", lambda said: said[0].update(ns=m["crash_ns"] - 10 ** 9))'
spoil wrong 'a wrong proof is not a lost value' 'what the machine says afterwards' 'answers("after.jsonl", proof="0" * 64)'
spoil counted 'a machine that counts on is not a new one' 'what the machine says afterwards' 'answers("after.jsonl", count=80)'
spoil calm-lie 'a wrong answer in a round without a crash' 'a wrong answer on the open connection' 'x[-2]["answer"]["proof"] = "0" * 64'
# These two are whole, and not as they have to be. Plain virtax lost nothing in them that a crash of ours explains.
unlike() { # unlike <round> <new name> <what> <change in Python>
  says "$3" 1 bash -c 'cp -R "$1" "$2" && cd "$2" && python3 -I -c "$3" && sha256sum -- *.jsonl *.txt meta.json > SHA256SUMS &&
    { bash "$4" check "$2" > /dev/null; echo $?; }' unlike "$results/$1" "$dir/$2" "$4" "$rounds/plain.sh"
}
unlike plain-1 unplanted 'a loss for which nothing was planted' \
  'import json; m = json.load(open("meta.json")); m["planted"] = 0; json.dump(m, open("meta.json", "w")); open("console-1.txt", "w").write("nothing\n")'
unlike plain-calm reset 'a connection that is reset late in a round without a crash' \
  's = open("caller.jsonl").read(); assert "time is over" in s; open("caller.jsonl", "w").write(s.replace("time is over", "ConnectionResetError: reset"))'
copy_of plain-1 short
grep caller.jsonl "$results/plain-1/SHA256SUMS" > "$dir/short/SHA256SUMS"
says 'a round of which only one file is listed ends with 2' 2 ends "$dir/short"
copy_of plain-1 torn
head -c 3000 "$results/plain-1/caller.jsonl" > "$dir/torn/caller.jsonl"
again torn
says 'a round with half a file ends with 2' 2 ends "$dir/torn"
says 'one round three times is one round' '1 rounds with virtax v0.1.18: 1 lost everything, 0 did not
2 rounds have no result, and the line of each says why: 2 incomplete, 0 invalid' \
  bash -c "bash '$rounds/plain.sh' check '$results/plain-1' '$results/plain-1' '$results/plain-1' | tail -2"
copy_of plain-2 later-release
sed -i 's/vx 0\.1\.18, /vx 0.1.19, /' "$dir/later-release/meta.json"
again later-release
says 'rounds with two releases of virtax are never one number' '1 rounds with virtax v0.1.18: 1 lost everything, 0 did not
1 rounds with virtax v0.1.19: 1 lost everything, 0 did not' bash -c "bash '$rounds/plain.sh' check '$results/plain-1' '$dir/later-release' | tail -2"

says 'a round that did not begin ends with 2' 2 \
  bash -c "AYW_STATE='$dir/none' AYW_NET=252 bash '$rounds/plain.sh' run 1 '$dir/served' 2> /dev/null; echo \$?"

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
# Whose server it is. The number in the file is that of another program by now, first of one with the same name from another
# folder, then of one that was even told our file, but does not have it open as QEMU has it.
mine=$dir/state/ayw252-1
hand() { AYW_STATE=$dir/state AYW_NET=252 bash "$here/server.sh" "$@"; }
python3 -I -c 'import time; time.sleep(30)' -name ayw252-1 &
strange=$!
echo "$strange" > "$mine/qemu.pid"
takes 'a server whose number another program has by now is down' hand down 1 --hard
if kill "$strange" 2> /dev/null; then ok 'and that program lives on'; else no 'that program was stopped'; fi
python3 -I -c 'import time; time.sleep(30)' -name ayw252-1 -pidfile "$mine/qemu.pid" &
strange=$!
stops 'a program with the words of our server, and not its file' 'whether it runs cannot be said' hand forget 1
if kill "$strange" 2> /dev/null && [ -f "$mine/console.txt" ]; then ok 'it lives on, and nothing is deleted'; else no 'it was stopped, or the folder is gone'; fi
wait "$strange" 2> /dev/null || true
rm -- "$mine/qemu.pid"
AYW_SESSION=$mine stops 'the name of a session that is over opens nothing' 'does not have ayw252-1 any more' hand down 1
stops 'a console that cannot be read' 'could not be read' faults "$dir/shim:$PATH"

copy_of plain-1 sick
echo '[    5.0] systemd[1]: segfault at 7f9db17fffb0 ip 0 sp 0 error 46 in libc.so.6 (planted)' > "$dir/sick/faults.txt"
again sick
says 'a round on a server that died of the computer ends with 3' 3 ends "$dir/sick"
says 'and all of them are counted' '2 rounds with virtax v0.1.18: 1 lost everything, 0 did not, 1 calm and kept everything
2 rounds have no result, and the line of each says why: 1 incomplete, 1 invalid' \
  bash -c "bash '$rounds/plain.sh' check '$results/plain-1' '$results/plain-calm' '$dir/changed' '$dir/sick' 2> /dev/null | tail -2"

# The number of the release stands in virtax.txt and nowhere else, apart from the page that people read. There it has to be the same,
# but for a result: that one names the release that it was measured with.
numbers=$(grep -nE '[0-9]+\.[0-9]+\.[0-9]+' "$here"/{image,server,release,common}.sh "$here"/{try,doctor}.py "$rounds"/{plain.sh,plain.py,arms.py} "$here/../../try" |
  grep -F "$virtax" || true)
if [ -z "$numbers" ]; then ok 'no script names the release of virtax'; else no "a script names the release of virtax: $(head -1 <<< "$numbers")"; fi
says 'the page names this release' "virtax v$virtax" bash -c "sed -e '/made by tests/,/end of what/d' -e '/<!-- fact: /d' '$here/../../README.md' | grep -oE 'virtax v[0-9.]*[0-9]' | sort -u"

# A command that fails where nobody expected it: each script says where it broke off. The same line is planted into all of
# them, right behind the one by which they get their common words.
cp -R "$here/.." "$dir/planted"
for script in qemu/image qemu/server qemu/release qemu/servertest qemu/clean-seat rounds/plain; do
  file=$dir/planted/$script.sh
  sed -i '/^\. ".*\/\(common\|checks\)\.sh"$/a planted() { ls -d /not/there; }\nplanted' "$file"
  line=$(grep -n '^planted()' "$file" | cut -d: -f1)
  stops "$script.sh breaks off" "^STOPPED at ${file##*/}:$line: ls -d /not/there (ended with 2)" bash "$file" show 1
done
# And the same behind all that the script defines itself, right before it looks at its words: by then a function of its own
# could have taken the place of one of the common ones. It has to say so at once.
cp -R "$here/.." "$dir/late"
for script in image server; do
  file=$dir/late/qemu/$script.sh
  # shellcheck disable=SC2016 # these are the words of the script
  line=$(grep -nE '^case ("\$\{1:-\}:\$#"|\$what) in' "$file" | tail -1 | cut -d: -f1)
  sed -i "${line}i ls -d /not/there" "$file"
  AYW_CACHE=$dir/late/cache AYW_STATE=$dir/late/state stops "$script.sh breaks off behind its own functions" \
    "^STOPPED at $script.sh:$line: ls -d /not/there (ended with 2)" timeout 10 bash "$file" show 1
done
# So no script gives a second meaning to a common name.
defines() { sed -nE 's/^ *([a-z_]+)\(\).*/\1/p' "$@" | sort -u; }
twice() { # twice <folder>: which script defines a common name again, and which one
  local file common looked=0
  for file in "$1"/qemu/*.sh "$1"/rounds/*.sh; do
    case $(grep -oE '^\. ".*/(common|checks)\.sh"$' "$file") in
      *common.sh\") common=("$1/qemu/common.sh") ;;
      *checks.sh\") common=("$1/qemu/common.sh" "$1/qemu/checks.sh") ;;
      *) continue ;;
    esac
    looked=$((looked + 1))
    comm -12 <(defines "${common[@]}") <(defines "$file") | sed "s,^,${file##*/}: ,"
  done
  [ "$looked" -ge 7 ] || echo "only $looked scripts were looked at"
}
says 'no script defines a common name again' '' twice "$here/.."
echo 'need() { :; }' >> "$dir/late/qemu/image.sh"
says 'and one that does is found' 'image.sh: need' twice "$dir/late"
# What is looked at by the script itself is no such end.
# shellcheck disable=SC2016 # the script puts these in
printf '. "%s"\nplanted() { ls -d /not/there; }\nif planted; then exit 3; fi\n[ -z "$(planted || true)" ]\necho through\n' "$here/common.sh" > "$dir/calm.sh"
says 'a failure that a script looks at itself does not count as one' 'through' bash -c "bash -euo pipefail '$dir/calm.sh' 2> '$dir/calm.txt'; grep STOPPED '$dir/calm.txt' || [ \$? = 1 ]"


# The console of a server is read while it is written.
seen_so_far() { printf '[   21.6] sysrq: Trigger a crash\n[   21.6] Kernel panic - not syncing: sysrq t%s' "$1" | planted_end sysrq || echo 'not yet'; }
says 'half a line is not taken for a line' 'not yet' seen_so_far ''
says 'and the whole one is' '[   21.6] Kernel panic - not syncing: sysrq triggered crash' seen_so_far $'riggered crash\n[   21.7] CPU: 2'
# Linux 6.17 says nothing there of a panic that came out of an interrupt from outside, and the second one says it instead.
told=$'[   10.0] EXT4-fs (nvme0n1): mounted\n[    0.0] Linux version 6.17.0-42-generic\nraise-first: what ended the dead Linux is not known: it ended for an NMI, which can be a person\'s order or an error of the hardware'
ended_as() { printf '%s' "$2" | planted_end "$1" || echo 'not yet'; }
says 'the second Linux says that the first ended for an interrupt' "${told##*$'\n'}" ended_as nmi "$told"$'\n'
says 'and half of that line is not taken for it' 'not yet' ended_as nmi "$told"
says 'nor is it when the panic was to come from somewhere else' 'not yet' ended_as sysrq "$told"$'\n'
says 'a panic that is on the console comes first' '[   21.6] Kernel panic - not syncing: NMI: Not continuing' \
  ended_as nmi $'[   21.6] Kernel panic - not syncing: NMI: Not continuing\n'"$told"$'\n'

# A place on the internet that does not answer, and one that does not have what we ask for.
fetches() { # fetches <what apt says>: the last line and the code of a test script in which this is all that happens
  # shellcheck disable=SC2016 # the shell in there puts these in
  bash -c '. "$0"; takes planted bash -c "echo \"E: Failed to fetch https://archive/package  $1\"; exit 100"; finish planted 1' "$here/checks.sh" "$1" | tail -1
  echo "ended with ${PIPESTATUS[0]}"
}
says 'a place that does not answer is no failure, and no success' $'planted: 0 of 1, 1 not reached\nended with 2' fetches '503  Service Unavailable'
says 'one that does not have it is a failure' $'planted: 0 of 1\nended with 1' fetches '404  Not Found'

finish selftest 123
