#!/usr/bin/env bash
# virtax with our programs on this rented server: one node, by virtax's own installer, as tests/qemu/server.sh does it in a
# virtual one. It runs on the server itself, as root, and logs in to this same server as from an owner's computer.
# Usage: virtax.sh <folder of programs>       what tests/qemu/release.sh made, unpacked; once more: brings it to these programs
#        virtax.sh release                    virtax as its makers publish it (tests/qemu/virtax.txt), for a control without us
#        virtax.sh keep                       its services may run after a restart too
#
# virtax puts a program of its own onto the network card. If that cuts this server off, nobody can log in and undo it. So
# the hardware watchdog runs meanwhile, and until "keep" the services start only while a file in /run is there: the start
# after the watchdog is one without them.
#
# virtax takes its packets before the server's own firewall sees them. So its range for hosts stays out of the cluster's
# file: with it, ports 80 and 443 of this server are open to everyone as soon as the ingress node runs, whatever ufw says.
# WATCHDOG is the time in seconds that the whole of it may take (900). AYW_CACHE see tests/qemu/image.sh.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
die() { echo "$1" >&2; exit 1; }
[ $# = 1 ] || die "usage: virtax.sh <folder of programs>|release|keep"
[ "$(id -u)" = 0 ] || die 'run this as root'
may=/run/virtax-may-run units=(control console storage worker ingress single-node)
if [ "$1" = keep ]; then
  for unit in "${units[@]}"; do
    rm -f "/etc/systemd/system/virtax-$unit.service.d/90-only-now.conf"
  done
  systemctl daemon-reload
  exit
fi
[ "$1" = release ] || [ -d "$1" ] || die "$1 is not a folder"
guest=$(sed -n '/^guest=/{s///p;q}' "$here/../qemu/server.sh") # its first line has the one name, the next one three places for it
from=$(bash "$here/../qemu/image.sh" virtax "$1")
version=$(ls "$from/releases")

# However this ends, the watchdog is not to restart a server that is well. One that virtax cut off it has to bring back, because
# nobody can log in there any more.
web=''
ended() {
  local code=$?
  [ -z "$web" ] || kill "$web" 2> /dev/null || true # ignored: it has ended by itself
  [ "$code" != 0 ] || return 0
  if curl -sS --max-time 10 -o /dev/null https://storage.googleapis.com/ 2> /dev/null; then
    python3 -I "$here/watchdog.py" off >&2 || echo "THE WATCHDOG MAY STILL RUN: call $here/watchdog.py off, or it restarts this server" >&2
  else
    echo "this server does not reach the outside: the watchdog runs on and restarts it within ${WATCHDOG:-900} s, without virtax" >&2
  fi
}
trap ended EXIT
python3 -I "$here/watchdog.py" crash "${WATCHDOG:-900}"
: > "$may"
for unit in "${units[@]}"; do
  mkdir -p "/etc/systemd/system/virtax-$unit.service.d"
  printf '[Unit]\nConditionPathExists=%s\n' "$may" > "/etc/systemd/system/virtax-$unit.service.d/90-only-now.conf"
done
systemctl daemon-reload

card=$(ip -j route show default | jq -r '.[0].dev // empty')
[ -z "$card" ] || address=$(ip -j -4 address show dev "$card" | jq -r '.[0].addr_info[0].local // empty')
if [ -z "$card" ] || [ -z "$address" ]; then die 'this server has no way out by IPv4'; fi
[ -d /root/cluster ] || mkdir -m 700 /root/cluster
cd /root/cluster
port=$(python3 -I -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
python3 -I -m http.server --bind 127.0.0.1 --directory "$from" "$port" > web.txt 2>&1 &
web=$!
curl -fsS --retry 20 --retry-connrefused --retry-delay 1 -o SHA256SUMS "http://127.0.0.1:$port/releases/$version/SHA256SUMS"
install -m 755 "$from/releases/$version/virtax-install-linux-x86_64" virtax-install
echo "$(sed -n 's/ .*virtax-install-linux-x86_64$//p' SHA256SUMS)  virtax-install" | sha256sum --check --quiet

[ -f /root/.ssh/id_ed25519 ] || ssh-keygen -q -t ed25519 -N '' -f /root/.ssh/id_ed25519
grep -qF "$(cut -d' ' -f2 /root/.ssh/id_ed25519.pub)" /root/.ssh/authorized_keys ||
  echo "from=\"$address,127.0.0.1\" $(cat /root/.ssh/id_ed25519.pub)" >> /root/.ssh/authorized_keys
echo "$address $(cut -d' ' -f1,2 /etc/ssh/ssh_host_ed25519_key.pub)" >> /root/.ssh/known_hosts
[ -f cluster.toml ] || ./virtax-install init --example single-node > /dev/null
sed -i "s/ubuntu@192\.0\.2\.10/root@$address/; s/192\.0\.2\.10/$address/g; s/^outside = .*/outside = \"$card\"/
  s,^url = .*,url = \"http://127.0.0.1:$port\",; s/^version = .*/version = \"$version\"/" cluster.toml
awk -v RS= -v ORS='\n\n' '!/\n?use = "hosts"/' cluster.toml > narrow.toml
if grep -q '^use = "hosts"' narrow.toml || [ "$(grep -c '^\[\[cluster\.ranges\]\]' narrow.toml)" != 1 ]; then die 'the range for hosts is still there'; fi
mv narrow.toml cluster.toml
./virtax-install up cluster.toml > install.txt 2>&1 || { tail -n 20 install.txt >&2; exit 1; }

mkdir -p /usr/local/lib/vx
tar -xzf "$from/releases/$version/vx-linux-x86_64.tar.gz" -C /usr/local/lib/vx
cat > /usr/local/bin/vx << VX
#!/bin/sh
VIRTAX_API=$address VIRTAX_API_KEY=\$(cat /root/cluster/.virtax-state/api-key) exec /usr/local/lib/vx/vx "\$@"
VX
chmod 755 /usr/local/bin/vx
# The ingress node gets alive only when the server's firewall lets it reach the others, see docs/LIMITS.md.
worker() { grep -q '^worker-0 .* alive ' <<< "$(vx node list 2> /dev/null)"; }
for _ in $(seq 120); do ! worker || break; sleep 0.5; done
worker || die 'its worker does not get alive'
if [ ! -f /root/python.disk ]; then
  disk=$(vx disk from-image "$guest" --name python --json | jq -r .id)
  timeout 200 vx disk wait "$disk" > /dev/null
  echo "$disk" > /root/python.disk
fi
python3 -I "$here/watchdog.py" off
vx version
vx node list
