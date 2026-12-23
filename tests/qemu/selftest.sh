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
bad=0 count=0

ok() { count=$((count + 1)); echo "PASS  $1"; }
no() { count=$((count + 1)); bad=$((bad + 1)); echo "FAIL  $1"; }
takes() { # takes <what> <command...>
  local what=$1 said
  shift
  if said=$("$@" 2>&1); then ok "$what"; else no "$what: $(tail -1 <<< "$said")"; fi
}
stops() { # stops <what> <word in the reason> <command...>: it has to end with an error, and say why
  local what=$1 word=$2 said
  shift 2
  if said=$("$@" 2>&1); then no "$what: it went on"; return; fi
  if grep -q -- "$word" <<< "$said"; then
    ok "$what: $(tail -1 <<< "$said" | sed "s,$dir,(folder),g" | cut -c1-120)"
  else
    no "$what, but says: $(tail -1 <<< "$said")"
  fi
}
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

# What was made.
mkdir "$dir/ours"
echo 'not a real program' > "$dir/ours/virtax-vmm"
takes 'our own build' image virtax "$dir/ours"
takes 'our own build from the cache' image virtax "$dir/ours"
cp -R "$dir/ours" "$dir/ours2"
echo 'another one' > "$dir/ours2/virtax-worker"
change "$(echo "$dir"/cache/virtax-ours-*/releases/0.1.18/virtax-server-linux-x86_64.tar.gz)"
stops 'one byte changed in our own build' 'another hash' image virtax "$dir/ours"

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
serve "$served" "$dir/web.txt" || true
takes 'the served folder is handed out' curl -fsS -o /dev/null "http://127.0.0.1:${port:-1}/file.txt"
if [ -z "$web" ] || ! kill "$web" 2> /dev/null; then no 'the server for the folder did not run'; else ok 'the server for the folder ran until it was stopped'; fi
takes 'our own build, asked for from there' image virtax "$dir/ours2"
if [ -e "$dir/ran" ]; then no 'a planted Python file ran'; else ok 'no planted Python file ran'; fi
cd "$here"

# The same for each call of Python in these files: -I leaves the present folder and the user's settings out.
calls=$(grep -nE '(^|[^a-z])python3? +(-[^-]|"|[$])' "$here"/{common,image,server,selftest}.sh "$here"/../rounds/plain.sh | grep -vE ':[0-9]+: *#')
open=$(grep -vE 'python3? -I' <<< "$calls" || true)
if [ "$(wc -l <<< "$calls")" -ge 9 ] && [ -z "$open" ]; then
  ok "$(wc -l <<< "$calls") calls of Python, each with -I"
else
  no "Python without -I, $(grep -c . <<< "$open") of $(wc -l <<< "$calls"): $(head -1 <<< "${open#"$here"/}" | cut -c1-90)"
fi

echo "selftest: $((count - bad)) of $count"
[ "$bad" = 0 ] && [ "$count" -ge 20 ]
