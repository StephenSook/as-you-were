#!/usr/bin/env bash
# The refusals of server.sh and what it prints, on a stand-in for the server: "ssh" is a program of this test. The real
# thing needs a rented server.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
work=$(mktemp -d)
trap 'rm -r -- "$work"' EXIT
export AYW_STATE=$work PATH=$work/bin:$PATH ROOM=$work/room
dir=$work/metal-1
mkdir -m 700 "$dir" "$work/bin" "$ROOM"
: > "$dir/console.txt"; : > "$dir/lock"; : > "$dir/ssh.conf"
echo 'server.example ssh-ed25519 AAAAserver' > "$dir/known_hosts"
# What the server does with each command. deaf: nothing comes to the console. dog: how the watchdog's step ends. slow: how
# many seconds the login for the crash takes.
cat > "$work/bin/ssh" <<'SSH'
#!/usr/bin/env bash
[ "$1" != -G ] || { echo "identityfile $AYW_STATE/key"; exit; }
while [ "$1" != server ]; do shift; done
shift
echo "$*" >> "$ROOM/asked"
# The Linux that took this login is dead.
if [ -e "$ROOM/dies" ]; then rm "$ROOM/dies"; exec sleep 60; fi
says() { [ -e "$ROOM/deaf" ] || printf '[   12.000000] %s\r\n' "$1" >> "$AYW_STATE/metal-1/console.txt"; }
case $* in
  *as-you-were*) says "$(sed "s/.*<1>\(.*\)' .*/\1/" <<< "$*")" ;;
  *'- restart '* | *'- off'*) cat > /dev/null; [ ! -e "$ROOM/dog" ] ;;
  *sysrq-trigger*) sleep "$(cat "$ROOM/slow" 2> /dev/null || echo 0)"; says "Kernel panic - not syncing: $(cat "$ROOM/reason" 2> /dev/null || echo 'sysrq triggered crash')" ;;
  *kernel.panic*) echo 11111111-2222-3333-4444-555555555555 ;;
  *SSH_CONNECTION*) echo '192.0.2.1 5000 192.0.2.2 22' ;;
esac
SSH
chmod 755 "$work/bin/ssh"
failed=0
check() { # check <what> <text that has to be in it> <text>
  if [[ $3 == *"$2"* ]]; then echo "ok    $1"; else failed=$((failed + 1)); printf 'FAIL  %s\n  wanted: %s\n  got:    %s\n' "$1" "$2" "$3"; fi
}
try() { : > "$ROOM/asked"; said=$(bash "$here/server.sh" "$@" 2>&1) && code=0 || code=$?; said="$code $said"; }
crashed() { grep -c sysrq-trigger "$ROOM/asked" || true; }

try crash 1 --restart 2
check 'a crash' '0 planted=sysrq' "$said"
check 'a crash has the line of the panic' 'panic=[   12.000000] Kernel panic - not syncing: sysrq triggered crash' "$said"
check 'the watchdog comes before the crash' 'python3 -I - restart 600 sysctl' "$(grep -v 'as-you-were\|trigger' "$ROOM/asked" | cut -d' ' -f1-5 | xargs)"
echo 4 > "$ROOM/slow"
try crash 1 --restart 2
check 'a login that takes 4 s still crashes it' '0 planted=sysrq' "$said"
rm "$ROOM/slow"
touch "$ROOM/dog"
try crash 1 --restart 2
check 'no crash without a watchdog' '1 no watchdog runs there. NOTHING WAS CRASHED' "$said"
check 'and it is true' 0 "$(crashed)"
try wait 1
check 'a watchdog that runs on is said' '1 its watchdog still runs' "$said"
rm "$ROOM/dog"
mkdir "$work/meet"
PATIENCE=1 AYW_TOGETHER=$work/meet:2 try crash 1 --restart 2
check 'no crash when another server is not ready' '1 the others are not ready. NOTHING WAS CRASHED' "$said"
check 'and none came' 0 "$(crashed)"
check 'and its watchdog is stopped' "python3 -I - off" "$(tail -n 1 "$ROOM/asked")"
: > "$work/meet/ready-2"
AYW_TOGETHER=$work/meet:2 try crash 1 --restart 2
check 'a crash with another one that is ready' '0 planted=sysrq' "$said"
try faults 1
check 'a console without errors of the hardware' '0 ' "$said"
echo '[   13.0] mce: [Hardware Error]: Machine check events logged' >> "$dir/console.txt"
try faults 1
check 'one with' '3 [   13.0] mce: [Hardware Error]' "$said"
: > "$dir/console.txt"
touch "$ROOM/dies"
from=$SECONDS
try wait 1
check 'a login that never ends is given up' '0 ' "$said"
check 'and soon' yes "$([ $((SECONDS - from)) -lt 20 ] && echo yes || echo "after $((SECONDS - from)) s")"
touch "$ROOM/deaf"
try crash 1 --restart 2
check 'no crash when the console is not heard' '1 its console is not heard here. NOTHING WAS CRASHED' "$said"
check 'and that is true' 0 "$(crashed)"
rm "$ROOM/deaf"
echo 'Fatal exception' > "$ROOM/reason"
try crash 1 --restart 2
check 'another panic is not the planted one' '1 it panicked by itself' "$said"
try show 1
check 'the server' 'address=192.0.2.2' "$said"
check 'its key' 'host_key=ssh-ed25519 AAAAserver' "$said"
check 'the key that must not get into a file' "login_file=$work/key" "$said"
check 'who listens' 'listener_address=192.0.2.1' "$said"
chmod 755 "$dir"
try show 1
check 'a folder that others can read' '1 '"$dir"' is not a folder' "$said"
printf 'one\n[ 1.0] [UFW BLOCK] SRC=192.0.2.7\r\n[ 2.0] two\r\npart' | python3 -I "$here/hear.py" "$work/heard"
check 'the console holds no stranger and no half of a line' '6f6e650a5b20322e305d2074776f0d0a.' "$(od -An -v -tx1 "$work/heard" | tr -d ' \n')."
printf ' <TASK>\r\n\376[    0.000000] Linux version 7\r\nM\303\274hle\n\376[ 3.0] [UFW BLOCK] SRC=192.0.2.7\n' | python3 -I "$here/hear.py" "$work/torn"
check 'a new Linux begins a line, also behind a torn sign' '1' "$(grep -c '^\[    0\.000000\] Linux version 7' "$work/torn")"
check 'other letters stay, and the stranger does not' 4dc3bc686c650a "$(tail -n 1 "$work/torn" | od -An -tx1 | tr -d ' ')"
# A round searches the console for a line of its own, and what Linux says stands right behind the prompt for a login.
printf 'server login: [   84.2] a round\r\nserver login: [   84.3] [UFW BLOCK] SRC=192.0.2.7\r\nask at login: here\r\n' | python3 -I "$here/hear.py" "$work/at-once"
check 'a prompt for a login ends a line, and nothing else that looks a bit like one' 'server login: |[   84.2] a round|ask at login: here|' "$(tr -d '\r' < "$work/at-once" | tr '\n' '|')"
# The servers with the machines, 61 and 62, are asked to knock at the callers' door. First they do it from here, then they get no
# way through.
printf '%s 127.0.0.1 127.0.0.2\n' 60 61 62 > "$work/cluster.txt"
cat > "$work/bin/knocks" <<'KNOCKS'
#!/usr/bin/env bash
exec bash -c "$3"
KNOCKS
printf '#!/usr/bin/env bash\n' > "$work/bin/silent"
chmod +x "$work/bin/knocks" "$work/bin/silent"
echo 'me 127.0.0.1' >> "$work/cluster.txt"
# shellcheck disable=SC2016 # read by the other bash
knock='die() { echo "$1"; exit 1; }; here=$1; . "$here/cluster.sh"; server=$2; fresh'
door() { # door <the program in the place of server.sh>
  local code=0
  said=$(bash -c "$knock" - "$here" "$work/bin/$1" 2>&1) || code=$?
  said="$code $said"
}
door knocks
check 'a machine will reach its caller' '0 ' "$said"
door silent
check 'or this says who has to be let in' '1 server 61 cannot open a connection to 127.0.0.1, where the callers are. Let in there what comes from 127.0.0.1' "$said"
# On a server that never had virtax the machine's image is fetched. Its name stands in two lines of another file.
# shellcheck disable=SC2016 # read by the other bash
read -ra images < <(bash -c 'here=$1; eval "$(grep "^guest=" "$here/virtax.sh")"; echo $guest' - "$here")
check 'the image of the machine has three places' '3 docker.io public.ecr.aws mirror.gcr.io' "${#images[@]} ${images[*]%%/*}"
check 'and is the same one in each' '1 python:3.12-alpine@sha256:' "$(printf '%s\n' "${images[@]##*/}" | sort -u | wc -l) ${images[0]##*/}"
echo "$failed failed"
[ "$failed" = 0 ]
