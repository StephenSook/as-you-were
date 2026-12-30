#!/usr/bin/env bash
# virtax.sh on a stand-in for a rented server: its folders lie in one of this test, and ip, id, systemctl, curl to the outside,
# virtax's installer, vx and the watchdog are programs of this test. The real thing needs a rented server.
# It asks for one image, and that the watchdog never runs on when the script has ended and the server can still be reached.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
work=$(mktemp -d)
trap 'rm -r -- "$work"' EXIT
mkdir -p "$work/tree/tests/metal" "$work/tree/tests/qemu" "$work/bin" "$work/from/releases/0.0.0+test"
export ROOM=$work/room CURL
CURL=$(command -v curl)

# The script as it is, with its places in the folder of this test.
sed "s,/root/,$ROOM/root/,g; s,/etc/s,$ROOM/etc/s,g; s,/run/virtax,$ROOM/run/virtax,g; s,/usr/local/,$ROOM/usr/local/,g" "$here/virtax.sh" > "$work/tree/tests/metal/virtax.sh"
cp "$here/../qemu/server.sh" "$work/tree/tests/qemu/server.sh"
printf 'echo "%s"\n' "$work/from" > "$work/tree/tests/qemu/image.sh"
cat > "$work/tree/tests/metal/watchdog.py" <<'DOG'
import os, sys
with open(os.environ["ROOM"] + "/dog", "a") as said:
    print(*sys.argv[1:], file=said)
DOG
fake() { cat > "$work/bin/$1"; chmod 755 "$work/bin/$1"; }
fake id <<< $'#!/bin/sh\necho 0'
fake systemctl <<< $'#!/bin/sh\nexit 0'
fake sleep <<< $'#!/bin/sh\nexit 0'
fake ip <<'IP'
#!/usr/bin/env bash
case $* in
  *route*) if [ -e "$ROOM/no-way" ]; then echo '[]'; else echo '[{"dev":"net0"}]'; fi ;;
  *address*) echo '[{"addr_info":[{"local":"192.0.2.2"}]}]' ;;
esac
IP
fake curl <<'CURL'
#!/usr/bin/env bash
case $* in *https://*) [ ! -e "$ROOM/cut" ] || exit 28 ;; *) exec "$CURL" "$@" ;; esac
CURL

# A release with an installer and a vx that say what they were asked.
cat > "$work/from/releases/0.0.0+test/virtax-install-linux-x86_64" <<'INSTALL'
#!/usr/bin/env bash
if [ "$1" = init ]; then
  mkdir -p .virtax-state; echo key > .virtax-state/api-key
  printf '[release]\nurl = "x"\nversion = "latest"\n\n[cluster]\nssh = "ubuntu@192.0.2.10"\n\n[[cluster.ranges]]\nuse = "ports"\n\n[[cluster.ranges]]\nuse = "hosts"\n' > cluster.toml
elif [ -e "$ROOM/no-up" ]; then echo 'it does not come up'; exit 1
fi
INSTALL
cat > "$work/vx" <<'VX'
#!/usr/bin/env bash
echo "$*" >> "$ROOM/asked"
case $* in
  'node list') echo 'worker-0  192.0.2.2  alive ' ;;
  'disk from-image'*) [ "$#" = 6 ] && [[ $3 != *[[:space:]]* ]] || { echo "not an image: $3" >&2; exit 1; }; echo '{"id":"dsk_1"}' ;;
esac
VX
chmod 755 "$work/vx"
tar -C "$work" -czf "$work/from/releases/0.0.0+test/vx-linux-x86_64.tar.gz" vx
(cd "$work/from/releases/0.0.0+test" && sha256sum -- * > SHA256SUMS)

failed=0
check() { # check <what> <text that has to be in it> <text>
  if [[ $3 == *"$2"* ]]; then echo "ok    $1"; else failed=$((failed + 1)); printf 'FAIL  %s\n  wanted: %s\n  got:    %s\n' "$1" "$2" "$3"; fi
}
try() { # try <what is wrong with this server>...
  local wrong
  [ ! -d "$ROOM" ] || rm -r -- "$ROOM"
  mkdir -p "$ROOM"/root/.ssh "$ROOM"/etc/ssh "$ROOM"/etc/systemd/system "$ROOM"/run "$ROOM"/usr/local/bin "$ROOM"/usr/local/lib
  echo 'ssh-ed25519 AAAAserver root@server' > "$ROOM/etc/ssh/ssh_host_ed25519_key.pub"
  : > "$ROOM/root/.ssh/authorized_keys"; : > "$ROOM/dog"; : > "$ROOM/asked"
  for wrong; do : > "$ROOM/$wrong"; done
  said=$(PATH=$ROOM/usr/local/bin:$work/bin:$PATH bash "$work/tree/tests/metal/virtax.sh" "$work/from" 2>&1) && code=0 || code=$?
  said="$code $said" dog=$(paste -sd , "$ROOM/dog")
}

try
check 'virtax comes onto the server' '(0)' "(${said%% *})"
image=$(sed -n 's/^guest=\(python:.*\)/\1/p' "$here/../qemu/server.sh")
check 'one image is asked for, by its hash' "disk from-image $image --name python --json" "$(cat "$ROOM/asked")"
check 'the watchdog runs first and is stopped at the end' '(crash 900,off)' "($dog)"
try no-way
check 'a server without a way out is refused' '1 this server has no way out by IPv4' "$said"
check 'and its watchdog is stopped' '(crash 900,off)' "($dog)"
try no-up
check 'an installer that fails is said' 'it does not come up' "$said"
check 'and the script fails too' '(1)' "(${said%% *})"
check 'and the watchdog is stopped, because the server reaches the outside' '(crash 900,off)' "($dog)"
try no-up cut
check 'when it does not reach the outside any more' 'the watchdog runs on and restarts it within 900 s' "$said"
check 'the watchdog is left to bring it back' '(crash 900)' "($dog)"
[ "$failed" = 0 ] || { echo "$failed failed"; exit 1; }
echo 'metal/virtax: all as wanted'
